#!/usr/bin/env python3
"""Private UI-only client for the isolated gateway. No remote shell or device tools."""
import hashlib, json, os, re, secrets, stat, sys, time, fcntl
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
import urllib.request, urllib.error

API="https://api.cloudflare.com/client/v4"
MARKER="MCA-GATEWAY-PROOF-V1"
CONFIG=Path.home()/".mca-gateway-proof.json"
WORKER=Path(__file__).with_name("gateway_pair_worker.mjs").read_text()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Failure(Exception):
    pass

class Client:
    def __init__(self, token):
        self.token = token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, url, token=None, data=None, content_type=None):
        headers = {'Accept': 'application/json', 'User-Agent': 'Termux-MCA/1.0'}
        if token is not None:
            headers['Authorization'] = 'Bearer ' + token
        if data is not None:
            headers['Content-Type'] = content_type or 'application/json'
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
        req = urllib.request.Request(url, method=method, headers=headers, data=data)
        try:
            with self.opener.open(req, timeout=20) as response:
                status = response.status
                raw = response.read(512001)
        except urllib.error.HTTPError as exc:
            with exc:
                status = exc.code
                raw = exc.read(512001)
        except (OSError, urllib.error.URLError) as exc:
            reason = getattr(exc, 'reason', exc)
            raise Failure(f'NETWORK_{type(reason).__name__}:{getattr(reason, "errno", "")}') from None
        if len(raw) > 512000:
            raise Failure('OVERSIZED_RESPONSE')
        try:
            body = json.loads(raw)
        except (UnicodeError, ValueError):
            body = None
        return status, body

    def api(self, method, path, data=None, content_type=None):
        status, body = self.request(method, API+path, self.token, data, content_type)
        if not 200 <= status < 300 or not isinstance(body, dict) or body.get('success') is not True:
            errors = body.get('errors', []) if isinstance(body, dict) else []
            codes = [str(e['code']) for e in errors if isinstance(e, dict) and isinstance(e.get('code'), int)]
            raise Failure(f'CLOUDFLARE_API_HTTP_{status} CODES={",".join(codes)}')
        return body.get('result')


def is_hex(x):
    return isinstance(x,str) and re.fullmatch(r'[0-9a-f]{64}',x) is not None

def base_valid(x):
    return isinstance(x,str) and re.fullmatch(r'https://termux-mca-gateway-[0-9a-f]{16}\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.workers\.dev',x) is not None

def read_config():
    try:
        fd=os.open(CONFIG,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1 or info.st_size>4096:
                raise Failure('PRIVATE_CONFIG_UNSAFE')
            with os.fdopen(fd,'r',closefd=False) as handle:
                cfg=json.load(handle)
        finally: os.close(fd)
    except (OSError,ValueError):
        raise Failure('PRIVATE_CONFIG_UNAVAILABLE') from None
    if not isinstance(cfg,dict) or not base_valid(cfg.get('base')) or not all(is_hex(cfg.get(k)) for k in ('client_secret','device_key','pair')):
        raise Failure('INVALID_PRIVATE_CONFIG')
    return cfg

def save_config(cfg):
    fd=os.open(CONFIG,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'w',closefd=False) as file:
            json.dump(cfg,file)
            file.flush();os.fsync(file.fileno())
    finally:os.close(fd)

def multipart(cfg,db_id):
    boundary='MCA'+secrets.token_hex(24)
    meta={'main_module':'worker.mjs','compatibility_date':'2025-01-01',
          'bindings':[{'type':'d1','name':'DB','database_id':db_id},
                      {'type':'plain_text','name':'BASE','text':cfg['base']},
                      {'type':'secret_text','name':'CLIENT_SECRET','text':cfg['client_secret']},
                      {'type':'secret_text','name':'DEVICE_KEY','text':cfg['device_key']}]}
    raw=b''
    for name,filename,ctype,data in [('metadata',None,'application/json',json.dumps(meta)),('worker.mjs','worker.mjs','application/javascript+module',WORKER)]:
        disp='Content-Disposition: form-data; name="'+name+'"'
        if filename:disp+='; filename="'+filename+'"'
        raw+=f'--{boundary}\r\n{disp}\r\nContent-Type: {ctype}\r\n\r\n'.encode()+data.encode()+b'\r\n'
    return raw+f'--{boundary}--\r\n'.encode(),'multipart/form-data; boundary='+boundary

def query(client,root,db_id,sql,params=None):
    body={'sql':sql}
    if params is not None: body['params']=params
    result=client.api('POST',root+'/d1/database/'+db_id+'/query',body)
    if not isinstance(result,list) or not result or any(not isinstance(r,dict) or r.get('success') is not True for r in result):
        raise Failure('D1_QUERY_NOT_CONFIRMED')

PENDING=CONFIG.with_name(CONFIG.name+'.pair-pending')
REPAIR_PENDING=CONFIG.with_name(CONFIG.name+'.oauth-repair-pending')
LOCK=CONFIG.with_name(CONFIG.name+'.app-lock')
def digest(code): return hashlib.sha256(code.encode()).hexdigest()
def at(path, cfg=None):
    global CONFIG
    original=CONFIG
    try:
        CONFIG=path
        return read_config() if cfg is None else save_config(cfg)
    finally: CONFIG=original

def device(client,cfg,op,body):
    status,data=client.request("POST",cfg["base"]+"/device/pair/"+op,cfg["device_key"],body)
    if status==404: raise Failure("GATEWAY_UPGRADE_REQUIRED")
    if status==409: raise Failure("PAIR_CONFLICT_OR_COOLDOWN")
    if status!=200 or not isinstance(data,dict) or data.get("version")!=1 or data.get("marker")!=MARKER:
        raise Failure("PAIR_ENDPOINT_HTTP_"+str(status))
    if type(data.get("matches")) is not bool or data.get("state") not in ("used","locked","expired","available") or type(data.get("seconds")) is not int or not 0<=data["seconds"]<=7200:
        raise Failure("INVALID_PAIR_STATUS")
    return data

def status(client,cfg):
    return device(client,cfg,"status",{"hash":digest(cfg["pair"])})

def check(client,cfg,mode):
    if REPAIR_PENDING.exists() or REPAIR_PENDING.is_symlink():
        raise Failure("OAUTH_REPAIR_PENDING")
    current=status(client,cfg)
    if PENDING.exists() or PENDING.is_symlink():
        pending=at(PENDING)
        if {k:v for k,v in pending.items() if k!="pair"}!={k:v for k,v in cfg.items() if k!="pair"}:
            raise Failure("PENDING_CONFIG_MISMATCH")
        newer=status(client,pending)
        if newer["matches"]:
            if read_config()!=cfg or at(PENDING)!=pending: raise Failure("LOCAL_CONFIG_CHANGED")
            os.replace(PENDING,CONFIG)
            cfg,current=pending,newer
            return cfg,current
        elif current["matches"]:
            # No confirmed write for the staged candidate. Reuse it only on explicit or eligible auto renewal.
            pass
        else: raise Failure("PAIR_HASH_MISMATCH")
    if not current["matches"]: raise Failure("PAIR_HASH_MISMATCH")
    if mode=="manual" or mode=="auto" and current["state"]=="expired":
        pending=at(PENDING) if PENDING.exists() or PENDING.is_symlink() else dict(cfg,pair=secrets.token_hex(32))
        if not (PENDING.exists() or PENDING.is_symlink()): at(PENDING,pending)
        device(client,cfg,"renew",{"previous":digest(cfg["pair"]),"next":digest(pending["pair"]),"mode":mode})
        current=status(client,pending)
        if not current["matches"]: raise Failure("PAIR_UPDATE_NOT_VERIFIED")
        if read_config()!=cfg or at(PENDING)!=pending: raise Failure("LOCAL_CONFIG_CHANGED")
        os.replace(PENDING,CONFIG)
        cfg=pending
    return cfg,current

def install(client,account,cfg):
    if not re.fullmatch(r"[0-9A-Fa-f]{32}",account): raise Failure("INVALID_ACCOUNT_ID")
    if not isinstance(client.token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",client.token): raise Failure("INVALID_API_TOKEN_FORMAT")
    if PENDING.exists() or PENDING.is_symlink() or REPAIR_PENDING.exists() or REPAIR_PENDING.is_symlink(): raise Failure("PRIOR_RENEWAL_PENDING")
    root="/accounts/"+account
    name,sub,_=urlsplit(cfg["base"]).hostname.split(".",2)
    if client.api("GET",root+"/workers/subdomain").get("subdomain")!=sub: raise Failure("ACCOUNT_SUBDOMAIN_MISMATCH")
    dbs=client.api("GET",root+"/d1/database?name="+quote(name))
    matches=[d for d in dbs if d.get("name")==name]
    if len(matches)!=1 or not re.fullmatch(r"[0-9a-fA-F-]{36}",matches[0].get("uuid","")): raise Failure("EXISTING_DATABASE_NOT_UNIQUE")
    dbid=matches[0]["uuid"]
    path=root+"/d1/database/"+dbid+"/query"
    result=client.api("POST",path,{"sql":"SELECT marker,hash FROM gateway_marker JOIN pairing ON pairing.id=gateway_marker.id WHERE gateway_marker.id=1"})
    if not isinstance(result,list) or len(result)!=1 or not result[0].get("success") or result[0].get("results")!=[{"marker":MARKER,"hash":digest(cfg["pair"])}]: raise Failure("DATABASE_PROOF_OR_PAIR_MISMATCH")
    public=Client(None)
    http,body=public.request("GET",cfg["base"]+"/health")
    if http!=200 or body!={"ok":True,"marker":MARKER}: raise Failure("PROOF_HEALTH_NOT_VERIFIED")
    http,body=public.request("POST",cfg["base"]+"/device/poll",cfg["device_key"],{"verify":True})
    if http!=400 or body!={"error":"invalid_request"}: raise Failure("DEVICE_KEY_NOT_VERIFIED")
    form=urlencode({"client_id":"mca-owner","client_secret":cfg["client_secret"],"grant_type":"mca_credential_probe"}).encode()
    http,body=public.request("POST",cfg["base"]+"/token",data=form,content_type="application/x-www-form-urlencoded")
    if http!=400 or body!={"error":"unsupported_grant_type"}: raise Failure("CURRENT_OAUTH_SECRET_NOT_VERIFIED")
    try:
        existing=status(public,cfg)
        if existing["matches"]: return existing
        raise Failure("PAIR_HASH_MISMATCH")
    except Failure as exc:
        if str(exc)!="GATEWAY_UPGRADE_REQUIRED": raise
    if read_config()!=cfg: raise Failure("LOCAL_CONFIG_CHANGED")
    data,kind=multipart(cfg,dbid)
    client.api("PUT",root+"/workers/scripts/"+name,data,kind)
    # No automatic repeated upload. Verify propagation through the device-only route.
    for i in range(5):
        try:
            result=status(public,cfg)
            if result["matches"]:
                http,_=public.request("POST",cfg["base"]+"/device/pair/status",None,{"hash":digest(cfg["pair"])})
                if http==401: return result
        except Failure: pass
        if i<4: time.sleep(2)
    raise Failure("UPGRADE_SUBMITTED_NOT_VERIFIED")

def main():
    fd=None
    try:
        action=json.loads(sys.stdin.readline(8193))
        mode=action.get("mode")
        if mode not in ("status","auto","manual","install"): raise Failure("INVALID_ACTION")
        fd=os.open(LOCK,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1: raise Failure("UNSAFE_LOCK")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg=read_config()
        client=Client(None)
        if mode=="install":
            admin=Client(action.pop("token",None))
            try: install(admin,action.get("account",""),cfg)
            finally: admin.token=None
            mode="status"
        cfg,state=check(client,cfg,mode)
        out={"ok":True,"state":state["state"],"seconds":state["seconds"],"mcp_url":cfg["base"]+"/mcp","client_id":"mca-owner","client_secret":cfg["client_secret"],"pair":cfg["pair"] if state["state"]=="available" else ""}
    except Failure as exc: out={"ok":False,"error":str(exc)}
    except (OSError,ValueError,KeyError,TypeError,AttributeError): out={"ok":False,"error":"LOCAL_OR_NETWORK_ERROR"}
    finally:
        if fd is not None: os.close(fd)
    # Only the secure native activity reads this private pipe; never log content.
    print(json.dumps(out))
if __name__=="__main__": main()
