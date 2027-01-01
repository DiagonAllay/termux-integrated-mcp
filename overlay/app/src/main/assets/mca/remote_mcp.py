"""Experimental authenticated Streamable HTTP MCP bridge for a free HTTPS tunnel.

V3 registry preserves the V1 engine. Never expose the companion UI port.
"""
import base64, hashlib, html, json, re, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs,urlencode,urlparse
import mca_full as mca
SCOPE="mca.tools"
def digest(x): return hashlib.sha256(x.encode()).hexdigest()
def pkce(x): return base64.urlsafe_b64encode(hashlib.sha256(x.encode()).digest()).decode().rstrip("=")
def single(q):
    if any(len(v)!=1 for v in q.values()): raise ValueError("Duplicate parameter.")
    return {k:v[0] for k,v in q.items()}
def valid_https(value,base=False):
    p=urlparse(value)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment: return False
    if base and (p.path not in ("","/") or p.query): return False
    return True
class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 16
    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(*args, **kwargs)
    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(8)
        return conn, address
    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise
    def handle_error(self, request, address):
        pass
    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()

class Remote:
    def __init__(self,base,redirect,allowed_tools=None):
        if not valid_https(base,True) or not valid_https(redirect): raise ValueError("Use exact HTTPS URLs.")
        self.tools=[x for x in mca.TOOLS if allowed_tools is None or x["name"] in allowed_tools]
        self.tool_names={x["name"] for x in self.tools}
        self.base=base.rstrip("/"); self.redirect=redirect; self.resource=self.base+"/mcp"; self.active=True
        self.client="mca-owner"; self.secret=secrets.token_urlsafe(32)
        self.pair=""; self.pair_until=0; self.failures=0
        self.tx={}; self.codes={}; self.tokens={}; self.refresh={}; self.lock=threading.RLock();self.server=None
        self.evidence={"mcp_initialize_count":0,"mcp_tools_list_count":0,"mcp_safe_probe_count":0}
    def new_pair(self):
        with self.lock:
            self.pair=secrets.token_urlsafe(18);self.pair_until=time.time()+600;self.failures=0
            return self.pair
    def details(self):
        with self.lock:
            self.prune()
            return {"mcp_url":self.resource,"client_id":self.client,"client_secret":self.secret,
                    "redirect":self.redirect,"pair_expires_in":max(0,int(self.pair_until-time.time())),
                    "running":self.server is not None,"authenticated_tokens":len(self.tokens),**self.evidence}
    def recorded(self,method,params,result):
        # Counters are session-local, no secrets, arguments or activity history.
        key={"initialize":"mcp_initialize_count","tools/list":"mcp_tools_list_count"}.get(method)
        if method=="tools/call" and params.get("name") in ("mobile_ping","termux_capabilities") and not result.get("isError",False):
            key="mcp_safe_probe_count"
        if key:
            with self.lock:self.evidence[key]+=1
    def prune(self):
        now=time.time()
        for d in (self.tx,self.codes,self.tokens,self.refresh):
            for k,v in list(d.items()):
                if v["until"]<now: d.pop(k,None)
    def authorize_request(self,p):
        with self.lock:
            self.prune()
            if len(self.tx)>=32: raise ValueError("Too many pending requests.")
            if p.get("client_id")!=self.client or p.get("redirect_uri")!=self.redirect or p.get("response_type")!="code":
                raise ValueError("Client or callback mismatch.")
            if p.get("resource",self.resource)!=self.resource or p.get("scope",SCOPE)!=SCOPE: raise ValueError("Resource or scope mismatch.")
            if p.get("code_challenge_method")!="S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}",p.get("code_challenge","")): raise ValueError("PKCE S256 required.")
            if not p.get("state") or len(p["state"])>1024: raise ValueError("State required.")
            rid=secrets.token_urlsafe(24);self.tx[rid]={"until":time.time()+300,"state":p["state"],"challenge":p["code_challenge"]}
            return rid
    def approve(self,rid,pair):
        with self.lock:
            self.prune()
            if rid not in self.tx or self.failures>=5 or time.time()>self.pair_until or not self.pair:
                raise ValueError("Pairing expired. Generate a new code on the owner device.")
            if not secrets.compare_digest(pair,self.pair):
                self.failures+=1;raise ValueError("Pairing denied.")
            item=self.tx.pop(rid);self.pair="";self.pair_until=0
            code=secrets.token_urlsafe(32);self.codes[digest(code)]={"until":time.time()+90,"challenge":item["challenge"]}
            sep="&" if urlparse(self.redirect).query else "?"
            return self.redirect+sep+urlencode({"code":code,"state":item["state"],"iss":self.base})
    def authenticate_client(self,p,auth):
        cli=p.get("client_id",""); sec=p.get("client_secret","")
        if auth.startswith("Basic "):
            if cli or sec: raise ValueError("Conflicting client authentication.")
            try: cli,sec=base64.b64decode(auth[6:],validate=True).decode().split(":",1)
            except Exception: raise ValueError("Invalid client authentication.") from None
        if not secrets.compare_digest(cli,self.client) or not secrets.compare_digest(sec,self.secret): raise ValueError("Invalid client authentication.")
    def exchange(self,p,auth=""):
        with self.lock:
            self.prune();self.authenticate_client(p,auth)
            if p.get("resource",self.resource)!=self.resource: raise ValueError("Resource mismatch.")
            grant=p.get("grant_type")
            if grant=="authorization_code":
                code=digest(p.get("code","")); item=self.codes.get(code)
                if not item or p.get("redirect_uri")!=self.redirect or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}",p.get("code_verifier","")) or not secrets.compare_digest(pkce(p["code_verifier"]),item["challenge"]):
                    raise ValueError("Invalid authorization grant.")
                self.codes.pop(code)
            elif grant=="refresh_token":
                if not self.refresh.pop(digest(p.get("refresh_token","")),None): raise ValueError("Invalid refresh grant.")
            else: raise ValueError("Unsupported grant.")
            if len(self.tokens)>=64 or len(self.refresh)>=64: raise ValueError("Session limit reached.")
            a=secrets.token_urlsafe(32);r=secrets.token_urlsafe(36)
            self.tokens[digest(a)]={"until":time.time()+1800};self.refresh[digest(r)]={"until":time.time()+86400}
            return {"access_token":a,"refresh_token":r,"token_type":"Bearer","expires_in":1800,"scope":SCOPE}
    def allowed(self,header):
        with self.lock:
            self.prune()
            return header.startswith("Bearer ") and digest(header[7:]) in self.tokens
    def start(self,port=17882):
        remote=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def reply(self,code,data=None,headers=None,ctype="application/json"):
                body=b"" if data is None else (json.dumps(data).encode() if ctype=="application/json" else data.encode())
                self.send_response(code);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(body)))
                self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Referrer-Policy","no-referrer")
                self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
                for k,v in (headers or {}).items(): self.send_header(k,v)
                self.end_headers()
                if body:self.wfile.write(body)
            def body(self,form=False):
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))!=1: raise ValueError("Invalid framing.")
                n=int(self.headers.get("Content-Length","0"))
                if n<1 or n>131072: raise ValueError("Invalid body length.")
                raw=self.rfile.read(n).decode()
                return single(parse_qs(raw,keep_blank_values=True)) if form else json.loads(raw)
            def origin_ok(self):
                origin=self.headers.get("Origin")
                return origin is None or origin==remote.base
            def do_GET(self):
                if not remote.active: return self.reply(503,{"error":"not_ready"})
                if not self.origin_ok():return self.reply(403,{"error":"origin_rejected"})
                p=urlparse(self.path)
                try:
                    if p.path=="/.well-known/oauth-authorization-server":
                        return self.reply(200,{"issuer":remote.base,"authorization_response_iss_parameter_supported":True,"authorization_endpoint":remote.base+"/authorize",
                           "token_endpoint":remote.base+"/token","response_types_supported":["code"],
                           "grant_types_supported":["authorization_code","refresh_token"],"code_challenge_methods_supported":["S256"],
                           "token_endpoint_auth_methods_supported":["client_secret_basic","client_secret_post"],"scopes_supported":[SCOPE]})
                    if p.path in ("/.well-known/oauth-protected-resource/mcp","/.well-known/oauth-protected-resource"):
                        return self.reply(200,{"resource":remote.resource,"authorization_servers":[remote.base],"scopes_supported":[SCOPE],"bearer_methods_supported":["header"]})
                    if p.path=="/authorize":
                        rid=remote.authorize_request(single(parse_qs(p.query,keep_blank_values=True)))
                        return self.reply(200,"<!doctype html><meta name='viewport' content='width=device-width'><title>Mobile Control Adapter</title><style>body{font:18px system-ui;max-width:32rem;margin:3rem auto;padding:1rem}input,button{font:inherit;padding:.6rem;width:100%;box-sizing:border-box;margin:.6rem 0}</style><h1>Pair your private adapter</h1><p>Generate a one-time code on the mobile owner's local adapter. This grants only bounded tools; the phone must still be armed.</p><form method='post' action='/authorize'><input type='hidden' name='request' value='"+html.escape(rid)+"'><label>One-time pairing code<input name='pair' type='password' required autocomplete='off'></label><button>Authorize this connection</button></form>",ctype="text/html")
                    return self.reply(405)
                except (ValueError,TypeError): return self.reply(400,{"error":"invalid_request"})
            def do_POST(self):
                if not remote.active: return self.reply(503,{"error":"not_ready"})
                if not self.origin_ok():return self.reply(403,{"error":"origin_rejected"})
                p=urlparse(self.path)
                try:
                    if p.path=="/authorize":
                        form=self.body(True);url=remote.approve(form.get("request",""),form.get("pair",""))
                        return self.reply(303,headers={"Location":url})
                    if p.path=="/token":
                        return self.reply(200,remote.exchange(self.body(True),self.headers.get("Authorization","")))
                    if p.path!="/mcp": return self.reply(404)
                    if not remote.allowed(self.headers.get("Authorization","")):
                        return self.reply(401,{"error":"unauthorized"},{"WWW-Authenticate":'Bearer resource_metadata="'+remote.base+'/.well-known/oauth-protected-resource/mcp", scope="'+SCOPE+'"'})
                    msg=self.body()
                    if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0": return self.reply(400)
                    i=msg.get("id")
                    method=msg.get("method");params=msg.get("params",{})
                    if "id" not in msg: return self.reply(202)
                    if method=="initialize":
                        v=params.get("protocolVersion")
                        result={"protocolVersion":v if v in mca.PROTOCOLS else mca.LATEST,"capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"mobile-control-adapter-remote","version":mca.VERSION}}
                    elif method=="tools/list": result={"tools":remote.tools}
                    elif method=="tools/call":
                        if not isinstance(params,dict) or not isinstance(params.get("name"),str): raise ValueError("Invalid tool.")
                        if params["name"] not in remote.tool_names:
                            result={"content":[{"type":"text","text":"Tool disabled by local owner."}],"isError":True}
                        else: result=mca.call(params["name"],params.get("arguments",{}))
                    elif method=="ping":result={}
                    else: return self.reply(200,{"jsonrpc":"2.0","id":i,"error":{"code":-32601,"message":"Method not found"}})
                    self.reply(200,{"jsonrpc":"2.0","id":i,"result":result})
                    remote.recorded(method,params,result)
                    return
                except (ValueError,TypeError,AttributeError,KeyError,UnicodeError,TimeoutError):
                    return self.reply(400,{"error":"invalid_request"})
        self.server=BoundedHTTPServer(("127.0.0.1",port),Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def stop(self):
        self.active=False
        if self.server: self.server.shutdown();self.server.server_close();self.server=None
        with self.lock: self.tokens.clear();self.refresh.clear();self.codes.clear();self.tx.clear();self.pair="";self.pair_until=0
