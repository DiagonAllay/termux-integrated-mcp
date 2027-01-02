#!/usr/bin/env python3
"""Private UI-only client for the isolated gateway. No remote shell or device tools."""
import hashlib, json, os, re, secrets, stat, sys, time, fcntl
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
import urllib.request, urllib.error

API="https://api.cloudflare.com/client/v4"
MARKER="MCA-GATEWAY-PROOF-V1"
TIMEOUT=20
LIMITS={"pair_seconds":(900,1800,3600,7200),"access_seconds":(300,900,1800),"refresh_seconds":(3600,21600,43200,86400),"code_seconds":(90,180,300),"probe_enabled":(0,1)}
CREATE_POLICY="CREATE TABLE IF NOT EXISTS gateway_policy(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL DEFAULT 0,generation INTEGER NOT NULL DEFAULT 0,pair_seconds INTEGER NOT NULL DEFAULT 7200,access_seconds INTEGER NOT NULL DEFAULT 1800,refresh_seconds INTEGER NOT NULL DEFAULT 86400,code_seconds INTEGER NOT NULL DEFAULT 300,probe_enabled INTEGER NOT NULL DEFAULT 1,last_renew INTEGER NOT NULL DEFAULT 0)"

CREATE_API_KEY="CREATE TABLE IF NOT EXISTS mcp_api_key(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL DEFAULT 0,hash TEXT,expires INTEGER NOT NULL DEFAULT 0)"
KEY_DAYS=(7,30,90)
CREATE_TOOL_SESSION='CREATE TABLE IF NOT EXISTS mca_tool_session(slot INTEGER PRIMARY KEY CHECK(slot=1),id TEXT NOT NULL,mode TEXT NOT NULL,tools TEXT NOT NULL,expires INTEGER NOT NULL,policy_revision INTEGER NOT NULL,auth_version INTEGER NOT NULL)'
CREATE_TOOL_JOB='CREATE TABLE IF NOT EXISTS mca_tool_job(slot INTEGER PRIMARY KEY CHECK(slot=1),id TEXT NOT NULL,session TEXT NOT NULL,name TEXT NOT NULL,args TEXT,state TEXT NOT NULL,claim TEXT,expires INTEGER NOT NULL,auth_hash TEXT NOT NULL,result TEXT)'

CONFIG=Path.home()/".mca-gateway-proof.json"
WORKER=Path(__file__).with_name("gateway_pair_worker.mjs").read_text()
RECOVERY_WORKER=Path(__file__).with_name("gateway_recovery_worker.mjs").read_text()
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
            with self.opener.open(req, timeout=TIMEOUT) as response:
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

def multipart(cfg,db_id,worker=None):
    boundary='MCA'+secrets.token_hex(24)
    meta={'main_module':'worker.mjs','compatibility_date':'2025-01-01',
          'bindings':[{'type':'d1','name':'DB','database_id':db_id},
                      {'type':'plain_text','name':'BASE','text':cfg['base']},
                      {'type':'secret_text','name':'CLIENT_SECRET','text':cfg['client_secret']},
                      {'type':'secret_text','name':'DEVICE_KEY','text':cfg['device_key']}]}
    raw=b''
    for name,filename,ctype,data in [('metadata',None,'application/json',json.dumps(meta)),('worker.mjs','worker.mjs','application/javascript+module',WORKER if worker is None else worker)]:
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
ROTATION_PENDING=CONFIG.with_name(CONFIG.name+'.v46-secret-pending')
RECOVERY_PENDING=CONFIG.with_name(CONFIG.name+'.recovery-pending')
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

def valid_policy(p):
    return isinstance(p,dict) and set(p)==set(LIMITS)|{"revision"} and type(p.get("revision")) is int and p["revision"]>=0 and all(type(p.get(k)) is int and p[k] in values for k,values in LIMITS.items())

def management(client,cfg,op="status",payload=None):
    http,data=client.request("POST",cfg["base"]+"/device/manage/"+op,cfg["device_key"],payload or {})
    if http==404: raise Failure("DASHBOARD_UPGRADE_REQUIRED")
    if http==409: raise Failure("STALE_GATEWAY_SETTINGS")
    if http!=200 or not isinstance(data,dict) or data.get("version")!=2 or data.get("marker")!=MARKER or not valid_policy(data.get("settings")):
        raise Failure("MANAGEMENT_HTTP_"+str(http))
    counts=data.get("counts"); events=data.get("events")
    if not isinstance(counts,dict) or set(counts)!={"requests","codes","access","refresh"} or any(type(v) is not int or not 0<=v<=1000000 for v in counts.values()):
        raise Failure("INVALID_GATEWAY_COUNTS")
    allowed={"authorize_ok","code_issued","token_received","token_invalid_client","token_invalid_target","token_bad_code","token_bad_redirect","token_bad_verifier","token_unknown_code","token_expired_code","token_pkce_mismatch","token_invalid_grant","token_issued","token_form_error","token_origin_rejected","token_issue_error","mcp_initialize","mcp_tools_list"}
    if not isinstance(events,dict) or set(events)-allowed or any(not isinstance(v,dict) or set(v)!={"count","last_seen"} or any(type(x) is not int or x<0 for x in v.values()) for v in events.values()):
        raise Failure("INVALID_GATEWAY_EVENTS")
    return {"settings":data["settings"],"counts":counts,"events":events}

def key_management(client,cfg,op="status",payload=None):
    http,data=client.request("POST",cfg["base"]+"/device/keys/"+op,cfg["device_key"],payload or {})
    if http==404: raise Failure("API_KEY_UPGRADE_REQUIRED")
    if http==409: raise Failure("STALE_KEY_SETTINGS")
    if http!=200 or not isinstance(data,dict) or set(data)!={"version","marker","revision","active","seconds"} or data.get("version")!=1 or data.get("marker")!=MARKER:
        raise Failure("KEY_ENDPOINT_HTTP_"+str(http))
    if type(data["revision"]) is not int or data["revision"]<0 or type(data["active"]) is not bool or type(data["seconds"]) is not int or not 0<=data["seconds"]<=90*86400 or data["active"]!=(data["seconds"]>0):
        raise Failure("INVALID_KEY_STATUS")
    return {k:data[k] for k in ("revision","active","seconds")}

def tool_management(client,cfg,op="status",payload=None):
    http,data=client.request("POST",cfg["base"]+"/device/tools/"+op,cfg["device_key"],payload or {})
    if http==404:raise Failure("CLOUD_TOOLS_UPGRADE_REQUIRED")
    if http!=200 or not isinstance(data,dict):raise Failure("CLOUD_TOOLS_HTTP_"+str(http))
    if op=="status":
        if data.get("version") in (1,2) and data.get("marker")==MARKER:raise Failure("CLOUD_TOOLS_UPGRADE_REQUIRED")
        if set(data)!={"version","marker","active","mode","seconds"} or data["version"]!=3 or data["marker"]!=MARKER or type(data["active"]) is not bool or data["mode"] not in ("","key","oauth") or type(data["seconds"]) is not int or not 0<=data["seconds"]<=300:
            raise Failure("INVALID_CLOUD_STATUS")
    return data

def cloud_engine():
    # Isolated Python; only the app's extracted, bundled assets may be imported.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import cloud_tools
    return cloud_tools

def cloud_start(client,cfg,action):
    engine=cloud_engine()
    session,seconds,tools=action.get("session"),action.get("seconds"),action.get("tools")
    mode=action.get("auth")
    if mode not in ("key","oauth"):raise Failure("INVALID_CLOUD_AUTH")
    command_mode=action.get("command_mode","manual")
    if command_mode not in ("manual","direct") or (command_mode=="direct" and action.get("direct_confirm")!="LOCAL_DIRECT_ARM"):
        raise Failure("DIRECT_COMMAND_CONFIRMATION_REQUIRED")
    engine.local_arm(session,seconds,tools,command_mode)
    try:
        result=tool_management(client,cfg,"arm",{"session":session,"seconds":seconds,"tools":tools,"mode":mode})
        if result!={"ok":True,"session":session,"seconds":seconds}:raise Failure("CLOUD_ARM_UNVERIFIED")
    except BaseException:
        engine.local_stop(session)
        raise
    return {"ok":True}

def cloud_extend(client,cfg,action):
    engine=cloud_engine()
    session=action.get("session")
    if engine.load_lease()["session"]!=session or action.get("confirm")!="EXTEND":
        raise Failure("INVALID_CLOUD_SESSION")
    # Start local deadline before requesting the remote refresh, so the phone
    # never grants more time than the verified 300-second server window.
    expires_at=time.time()+300
    monotonic_until=time.monotonic()+300
    try:
        result=tool_management(client,cfg,"extend",{"session":session,"seconds":300})
    except Failure as exc:
        if str(exc) in ("CLOUD_TOOLS_HTTP_400","CLOUD_TOOLS_UPGRADE_REQUIRED"):
            raise Failure("CLOUD_EXTENSION_UPGRADE_REQUIRED") from None
        raise
    if result!={"ok":True,"session":session,"seconds":300}:raise Failure("CLOUD_EXTENSION_UNVERIFIED")
    remaining=engine.local_extend(session,expires_at,monotonic_until)
    if remaining<=0:raise Failure("CLOUD_LEASE_ENDED")
    return {"ok":True,"seconds_remaining":remaining}

def cloud_poll(client,cfg,action):
    session=action.get("session")
    engine=cloud_engine()
    lease=engine.load_lease()
    if lease["session"]!=session:raise Failure("INVALID_CLOUD_SESSION")
    result=tool_management(client,cfg,"poll",{"session":session})
    if set(result)!={"job"}:raise Failure("INVALID_CLOUD_JOB_RESPONSE")
    job=result["job"]
    if job is None:return {"ok":True,"completed":False}
    if engine.validate_job(job,session) in engine.NATIVE:
        return {"ok":True,"completed":False,"native_job":job}
    try:out=engine.dispatch(job,session)
    except engine.core.ToolError:
        # Invalid jobs never reach a local tool, and no private exception is returned.
        raise Failure("CLOUD_JOB_REJECTED") from None
    if engine.load_lease()["session"]!=session:raise Failure("CLOUD_LEASE_ENDED")
    result=tool_management(client,cfg,"result",{"session":session,"id":job["id"],"claim":job["claim"],"result":out})
    if result!={"ok":True}:raise Failure("CLOUD_RESULT_NOT_VERIFIED")
    return {"ok":True,"completed":True,"tool_error":bool(out.get("isError"))}

def cloud_native_result(client,cfg,action):
    engine=cloud_engine()
    session,job,out=action.get("session"),action.get("job"),action.get("result")
    if engine.validate_job(job,session) not in engine.NATIVE:
        raise Failure("INVALID_NATIVE_JOB")
    if not isinstance(out,dict) or set(out)!={"isError","content"} or type(out["isError"]) is not bool or not isinstance(out["content"],list) or len(out["content"])!=1 or len(json.dumps(out).encode())>engine.MAX_RESULT:
        raise Failure("INVALID_NATIVE_RESULT")
    c=out["content"][0]
    if not isinstance(c,dict) or not ((set(c)=={"type","text"} and c["type"]=="text" and isinstance(c["text"],str)) or (job["name"]=="android_screenshot" and not out["isError"] and set(c)=={"type","mimeType","data"} and c["type"]=="image" and c["mimeType"]=="image/jpeg" and isinstance(c["data"],str) and len(c["data"])<=96000)):
        raise Failure("INVALID_NATIVE_RESULT")
    result=tool_management(client,cfg,"result",{"session":session,"id":job["id"],"claim":job["claim"],"result":out})
    if result!={"ok":True}:raise Failure("CLOUD_RESULT_NOT_VERIFIED")
    return {"ok":True,"completed":True,"tool_error":out["isError"]}

def cloud_stop(client,cfg,action):
    session=action.get("session")
    if not is_hex(session):raise Failure("INVALID_CLOUD_SESSION")
    cloud_engine().local_stop(session)
    result=tool_management(client,cfg,"stop",{"session":session})
    if result!={"ok":True}:raise Failure("CLOUD_STOP_NOT_VERIFIED")
    return {"ok":True}

def rotate_api_key(client,cfg,revision,days):
    if type(revision) is not int or revision<0 or type(days) is not int or days not in KEY_DAYS: raise Failure("INVALID_KEY_SETTINGS")
    # Only its SHA-256 digest is stored remotely. Plaintext exists on the private pipe
    # and protected copy dialog, never in the profile, preferences or diagnostics.
    key="mca_"+secrets.token_hex(32)
    state=key_management(client,cfg,"rotate",{"revision":revision,"days":days,"hash":digest(key)})
    if not state["active"] or state["revision"]!=revision+1: raise Failure("KEY_ROTATION_UNVERIFIED")
    http,body=client.request("POST",cfg["base"]+"/mcp-key",key,{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}})
    if http!=200 or not isinstance(body,dict) or body.get("id")!=1 or not isinstance(body.get("result"),dict) or not isinstance(body["result"].get("tools"),list):
        raise Failure("KEY_VERIFICATION_UNCONFIRMED_ROTATE_AGAIN")
    tools=body["result"]["tools"]
    if body.get("jsonrpc")!="2.0" or any(not isinstance(x,dict) or not isinstance(x.get("name"),str) for x in tools):
        raise Failure("KEY_VERIFICATION_UNCONFIRMED_ROTATE_AGAIN")
    names=[x["name"] for x in tools]
    expected={"mobile_ping",*cloud_engine().NAMES}
    # The disabled policy and legacy proof-only gateways remain supported.
    # For the extended catalog, reject missing, duplicate or unexpected names.
    if names not in ([],["mobile_ping"]) and (len(names)!=len(expected) or set(names)!=expected):
        raise Failure("KEY_VERIFICATION_UNCONFIRMED_ROTATE_AGAIN")
    return {**state,"api_key":key}

def check_identity(public,cfg):
    http,body=public.request("GET",cfg["base"]+"/health")
    if http!=200 or body!={"ok":True,"marker":MARKER}: raise Failure("PROOF_HEALTH_NOT_VERIFIED")
    http,body=public.request("POST",cfg["base"]+"/device/poll",cfg["device_key"],{"verify":True})
    if http!=400 or body!={"error":"invalid_request"}: raise Failure("DEVICE_KEY_NOT_VERIFIED")
    form=urlencode({"client_id":"mca-owner","client_secret":cfg["client_secret"],"grant_type":"mca_credential_probe"}).encode()
    http,body=public.request("POST",cfg["base"]+"/token",data=form,content_type="application/x-www-form-urlencoded")
    if http!=400 or body!={"error":"unsupported_grant_type"}: raise Failure("CURRENT_OAUTH_SECRET_NOT_VERIFIED")

def import_profile(client,new):
    if not isinstance(new,dict) or set(new)!={"base","client_secret","device_key","pair"} or not base_valid(new.get("base")) or not all(is_hex(new.get(k)) for k in ("client_secret","device_key","pair")):
        raise Failure("INVALID_PRIVATE_PROFILE")
    if any(p.exists() or p.is_symlink() for p in (PENDING,REPAIR_PENDING,ROTATION_PENDING)):
        raise Failure("PRIOR_RENEWAL_PENDING")
    # Only user-entered credentials are sent to the candidate host; never forward old secrets.
    check_identity(client,new)
    if not status(client,new)["matches"]: raise Failure("PAIR_HASH_MISMATCH")
    old=read_config() if CONFIG.exists() or CONFIG.is_symlink() else None
    staged=CONFIG.with_name(CONFIG.name+".import-"+secrets.token_hex(8))
    try:
        at(staged,new)
        if (read_config() if CONFIG.exists() or CONFIG.is_symlink() else None)!=old: raise Failure("LOCAL_CONFIG_CHANGED")
        os.replace(staged,CONFIG)
    finally:
        if staged.exists(): staged.unlink()
    return read_config()

def local_info(cfg):
    name=urlsplit(cfg["base"]).hostname.split(".")[0]
    return {"mcp_url":cfg["base"]+"/mcp","api_key_url":cfg["base"]+"/mcp-key","base":cfg["base"],"worker":name,"database":name,
            "client_id":"mca-owner","scope":"mca.probe","authorize":cfg["base"]+"/authorize","token_url":cfg["base"]+"/token","callback":"https://chatgpt.com/connector_platform_oauth_redirect"}

def probe_once(client,cfg):
    # Only the fixed random proof challenge is accepted; never dispatch a remote command.
    http,body=client.request("POST",cfg["base"]+"/device/poll",cfg["device_key"],{})
    if http!=200 or not isinstance(body,dict) or set(body)!={"job"}: raise Failure("PROBE_HTTP_"+str(http))
    job=body["job"]
    if job is None: return False
    if not isinstance(job,dict) or set(job)!={"id","challenge","claim"} or not all(is_hex(v) for v in job.values()):
        raise Failure("INVALID_PROBE_JOB")
    http,body=client.request("POST",cfg["base"]+"/device/result",cfg["device_key"],job)
    if http!=200 or body!={"ok":True}: raise Failure("PROBE_ACK_HTTP_"+str(http))
    return True

def credential_matches(client,cfg):
    form=urlencode({"client_id":"mca-owner","client_secret":cfg["client_secret"],"grant_type":"mca_credential_probe"}).encode()
    http,body=client.request("POST",cfg["base"]+"/token",data=form,content_type="application/x-www-form-urlencoded")
    if http==400 and body=={"error":"unsupported_grant_type"}: return True
    if http==401 and body=={"error":"invalid_client"}: return False
    raise Failure("CURRENT_OAUTH_SECRET_NOT_VERIFIED")

def rotate_secret(admin,account,cfg):
    # Same verified proof resource, same DB, same device key. Staged local recovery
    # precedes deployment; never retry an uncertain upload automatically.
    if any(p.exists() or p.is_symlink() for p in (PENDING,REPAIR_PENDING)): raise Failure("PRIOR_RENEWAL_PENDING")
    if not re.fullmatch(r"[0-9A-Fa-f]{32}",account) or not isinstance(admin.token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",admin.token): raise Failure("INVALID_ADMIN_INPUT")
    root="/accounts/"+account
    name,sub,_=urlsplit(cfg["base"]).hostname.split(".",2)
    if admin.api("GET",root+"/workers/subdomain").get("subdomain")!=sub: raise Failure("ACCOUNT_SUBDOMAIN_MISMATCH")
    dbs=admin.api("GET",root+"/d1/database?name="+quote(name))
    matches=[d for d in dbs if d.get("name")==name]
    if len(matches)!=1 or not re.fullmatch(r"[0-9a-fA-F-]{36}",matches[0].get("uuid","")): raise Failure("EXISTING_DATABASE_NOT_UNIQUE")
    dbid=matches[0]["uuid"]
    result=admin.api("POST",root+"/d1/database/"+dbid+"/query",{"sql":"SELECT marker,hash FROM gateway_marker JOIN pairing ON pairing.id=gateway_marker.id WHERE gateway_marker.id=1"})
    if len(result)!=1 or not result[0].get("success") or result[0].get("results")!=[{"marker":MARKER,"hash":digest(cfg["pair"])}]: raise Failure("DATABASE_PROOF_OR_PAIR_MISMATCH")
    public=Client(None)
    if not status(public,cfg)["matches"]: raise Failure("PAIR_HASH_MISMATCH")
    management(public,cfg)
    pending=at(ROTATION_PENDING) if ROTATION_PENDING.exists() or ROTATION_PENDING.is_symlink() else None
    if pending is not None and ({k:v for k,v in pending.items() if k!="client_secret"}!={k:v for k,v in cfg.items() if k!="client_secret"} or pending["client_secret"]==cfg["client_secret"]): raise Failure("ROTATION_PROFILE_MISMATCH")
    old_ok=credential_matches(public,cfg)
    if pending and credential_matches(public,pending) and not old_ok:
        if read_config()!=cfg or at(ROTATION_PENDING)!=pending: raise Failure("LOCAL_CONFIG_CHANGED")
        os.replace(ROTATION_PENDING,CONFIG)
        return read_config()
    if not old_ok: raise Failure("CURRENT_OAUTH_SECRET_NOT_VERIFIED")
    if pending is None:
        pending=dict(cfg,client_secret=secrets.token_hex(32))
        at(ROTATION_PENDING,pending)
    if read_config()!=cfg: raise Failure("LOCAL_CONFIG_CHANGED")
    query(admin,root,dbid,CREATE_TOOL_SESSION)
    query(admin,root,dbid,CREATE_TOOL_JOB)
    query(admin,root,dbid,CREATE_API_KEY)
    query(admin,root,dbid,"INSERT OR IGNORE INTO mcp_api_key(id) VALUES(1)")
    data,kind=multipart(pending,dbid)
    admin.api("PUT",root+"/workers/scripts/"+name,data,kind)
    for i in range(5):
        try:
            if credential_matches(public,pending) and not credential_matches(public,cfg) and status(public,pending)["matches"]:
                if read_config()!=cfg or at(ROTATION_PENDING)!=pending: raise Failure("LOCAL_CONFIG_CHANGED")
                os.replace(ROTATION_PENDING,CONFIG)
                return read_config()
        except Failure: pass
        if i<4: time.sleep(2)
    raise Failure("SECRET_ROTATION_SUBMITTED_NOT_VERIFIED")

def install(client,account,cfg):
    if not re.fullmatch(r"[0-9A-Fa-f]{32}",account): raise Failure("INVALID_ACCOUNT_ID")
    if not isinstance(client.token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",client.token): raise Failure("INVALID_API_TOKEN_FORMAT")
    if any(p.exists() or p.is_symlink() for p in (PENDING,REPAIR_PENDING,ROTATION_PENDING)): raise Failure("PRIOR_RENEWAL_PENDING")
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
    check_identity(public,cfg)
    try:
        existing=status(public,cfg)
        if not existing["matches"]: raise Failure("PAIR_HASH_MISMATCH")
    except Failure as exc:
        if str(exc)!="GATEWAY_UPGRADE_REQUIRED": raise
    try:
        management(public,cfg)
        key_management(public,cfg)
        tool_management(public,cfg)
        return status(public,cfg)
    except Failure as exc:
        if str(exc) not in ("DASHBOARD_UPGRADE_REQUIRED","API_KEY_UPGRADE_REQUIRED","CLOUD_TOOLS_UPGRADE_REQUIRED"): raise
    # Only the existing verified D1 receives the bounded additive migration.
    query(client,root,dbid,CREATE_POLICY)
    query(client,root,dbid,"INSERT OR IGNORE INTO gateway_policy(id) VALUES(1)")
    query(client,root,dbid,CREATE_TOOL_SESSION)
    query(client,root,dbid,CREATE_TOOL_JOB)
    query(client,root,dbid,CREATE_API_KEY)
    query(client,root,dbid,"INSERT OR IGNORE INTO mcp_api_key(id) VALUES(1)")
    if read_config()!=cfg: raise Failure("LOCAL_CONFIG_CHANGED")
    data,kind=multipart(cfg,dbid)
    client.api("PUT",root+"/workers/scripts/"+name,data,kind)
    # No automatic repeated upload. Verify propagation through the device-only route.
    for i in range(5):
        try:
            result=status(public,cfg)
            if result["matches"]:
                management(public,cfg)
                key_management(public,cfg)
                tool_management(public,cfg)
                http,_=public.request("POST",cfg["base"]+"/device/pair/status",None,{"hash":digest(cfg["pair"])})
                if http==401: return result
        except Failure: pass
        if i<4: time.sleep(2)
    raise Failure("UPGRADE_SUBMITTED_NOT_VERIFIED")

# Owner-confirmed recovery for a lost local profile. The existing live worker
# is temporarily replaced by a fail-closed maintenance version, then restored
# byte-for-byte from the bundled production Worker with fresh private bindings.
RECOVERY_ROWS = ("oauth_requests","oauth_codes","oauth_tokens","probe_job","mca_tool_session","mca_tool_job")
RECOVERY_SNAPSHOT_SQL = (
    "SELECT m.marker,p.hash AS pair_hash,g.revision,g.generation,g.pair_seconds,g.access_seconds,"
    "g.refresh_seconds,g.code_seconds,g.probe_enabled,k.revision AS key_revision,k.hash AS key_hash,"
    "k.expires AS key_expires,"+",".join("(SELECT count(*) FROM "+name+") AS "+name for name in RECOVERY_ROWS)
    +" FROM gateway_marker m JOIN pairing p ON p.id=m.id JOIN gateway_policy g ON g.id=m.id "
    "JOIN mcp_api_key k ON k.id=m.id WHERE m.id=1")
def recovery_snapshot(admin,root,dbid):
    result=admin.api("POST",root+"/d1/database/"+dbid+"/query",{"sql":RECOVERY_SNAPSHOT_SQL})
    if not isinstance(result,list) or len(result)!=1 or not isinstance(result[0],dict) or result[0].get("success") is not True:
        raise Failure("RECOVERY_DB_SCHEMA_NOT_VERIFIED")
    rows=result[0].get("results")
    if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):raise Failure("RECOVERY_DB_NOT_UNIQUE")
    r=rows[0]
    policy={k:r.get(k) for k in (*LIMITS,"revision")}
    if r.get("marker")!=MARKER or not is_hex(r.get("pair_hash")) or not valid_policy(policy):
        raise Failure("RECOVERY_DB_PROOF_MISMATCH")
    if any(type(r.get(k)) is not int or r[k]<0 for k in ("generation","key_revision","key_expires",*RECOVERY_ROWS)):
        raise Failure("RECOVERY_DB_SCHEMA_NOT_VERIFIED")
    if r.get("key_hash") is not None and not is_hex(r["key_hash"]):raise Failure("RECOVERY_KEY_RECORD_INVALID")
    return r

def recovery_resources(admin,public,account,base):
    if not isinstance(account,str) or not re.fullmatch(r"[0-9A-Fa-f]{32}",account) or not isinstance(admin.token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",admin.token):raise Failure("INVALID_ADMIN_INPUT")
    if not base_valid(base):raise Failure("INVALID_EXISTING_WORKER_BASE")
    root="/accounts/"+account.lower()
    name,sub,_=urlsplit(base).hostname.split(".",2)
    subdomain=admin.api("GET",root+"/workers/subdomain")
    if not isinstance(subdomain,dict) or subdomain.get("subdomain")!=sub:raise Failure("ACCOUNT_SUBDOMAIN_MISMATCH")
    dbs=admin.api("GET",root+"/d1/database?name="+quote(name))
    if not isinstance(dbs,list):raise Failure("EXISTING_DATABASE_NOT_UNIQUE")
    matches=[d for d in dbs if isinstance(d,dict) and d.get("name")==name]
    if len(matches)!=1 or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",matches[0].get("uuid","")):
        raise Failure("EXISTING_DATABASE_NOT_UNIQUE")
    dbid=matches[0]["uuid"]
    script=root+"/workers/scripts/"+name
    settings=admin.api("GET",script+"/settings")
    bindings=settings.get("bindings") if isinstance(settings,dict) else None
    if not isinstance(bindings,list) or len(bindings)!=4 or any(not isinstance(b,dict) for b in bindings):
        raise Failure("RECOVERY_WORKER_BINDINGS_MISMATCH")
    b={x.get("name"):x for x in bindings}
    if set(b)!={"BASE","DB","CLIENT_SECRET","DEVICE_KEY"} or b["DB"].get("type")!="d1" or b["DB"].get("database_id",b["DB"].get("id"))!=dbid or b["BASE"].get("type")!="plain_text" or b["BASE"].get("text")!=base or any(b[k].get("type")!="secret_text" for k in ("CLIENT_SECRET","DEVICE_KEY")):
        raise Failure("RECOVERY_WORKER_BINDINGS_MISMATCH")
    http,health=public.request("GET",base+"/health")
    if http!=200 or health!={"ok":True,"marker":MARKER}:raise Failure("PROOF_HEALTH_NOT_VERIFIED")
    return root,script,dbid,recovery_snapshot(admin,root,dbid)

def recovery_maintenance(public,cfg,reset=False):
    payload={"next":digest(cfg["pair"])}
    if reset:payload["previous"]=cfg["recovery"]["previous"]
    http,body=public.request("POST",cfg["base"]+"/device/recovery/"+("reset" if reset else "status"),cfg["device_key"],payload)
    if not reset and http in (401,404):return http,None
    if http!=200 or not isinstance(body,dict) or set(body)!={"version","marker","state"} or body.get("version")!=1 or body.get("marker")!=MARKER or body.get("state") not in ("locked","reset"):
        raise Failure("RECOVERY_MAINTENANCE_NOT_VERIFIED")
    return http,body["state"]

def stage_recovery(cfg):
    # Durably record fresh secrets before any live mutation. The admin token
    # is never persisted. Directory fsync protects against interrupted rename.
    at(RECOVERY_PENDING,cfg)
    fsync_home()
def fsync_home():
    fd=os.open(CONFIG.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def recovery_invariants(r,stage,reset):
    original=stage["recovery"]
    if any(r[k]!=original[k] for k in ("key_revision","key_hash","key_expires",*LIMITS)):
        raise Failure("RECOVERY_KEY_OR_POLICY_CHANGED")
    if r["pair_hash"]!= (digest(stage["pair"]) if reset else original["previous"]) or r["revision"]!=original["revision"]+int(reset) or r["generation"]!=original["generation"]+int(reset):
        raise Failure("RECOVERY_DATABASE_CONFLICT")
    if reset and any(r[k] for k in RECOVERY_ROWS):raise Failure("RECOVERY_RESET_NOT_VERIFIED")

def recovery_finish(admin,public,root,dbid,cfg):
    # Verify the regular production endpoints, not merely a healthy URL.
    check_identity(public,cfg)
    if not status(public,cfg)["matches"]:raise Failure("RECOVERY_PAIR_NOT_VERIFIED")
    if any(management(public,cfg)["counts"].values()):raise Failure("RECOVERY_OLD_OAUTH_NOT_CLEARED")
    key=key_management(public,cfg)
    if key["revision"]!=cfg["recovery"]["key_revision"] or tool_management(public,cfg)["active"]:raise Failure("RECOVERY_NOT_DISARMED")
    # API-key hash, expiry and revision must match, even if it expired during recovery.
    r=recovery_snapshot(admin,root,dbid)
    if any(r[k]!=cfg["recovery"][k] for k in ("key_revision","key_hash","key_expires",*LIMITS)) or r["pair_hash"]!=digest(cfg["pair"]) or r["revision"]!=cfg["recovery"]["revision"]+1 or r["generation"]!=cfg["recovery"]["generation"]+1 or any(r[k] for k in RECOVERY_ROWS if k!="probe_job"):
        raise Failure("RECOVERY_FINAL_INVARIANTS_FAILED")
    if CONFIG.exists() or CONFIG.is_symlink() or at(RECOVERY_PENDING)!=cfg:raise Failure("LOCAL_CONFIG_CHANGED")
    os.replace(RECOVERY_PENDING,CONFIG)
    fsync_home()
    return {"ok":True,**local_info(cfg),"api_key_active":key["active"],"recovered":True}

def recover_gateway(admin,public,account,base,confirm):
    if confirm!="RECOVER":raise Failure("CONFIRMATION_REQUIRED")
    if CONFIG.exists() or CONFIG.is_symlink():raise Failure("EXISTING_LOCAL_PROFILE_DO_NOT_RECOVER")
    if any(p.exists() or p.is_symlink() for p in (PENDING,REPAIR_PENDING,ROTATION_PENDING)):raise Failure("PRIOR_RENEWAL_PENDING")
    root,script,dbid,r=recovery_resources(admin,public,account,base)
    if RECOVERY_PENDING.exists() or RECOVERY_PENDING.is_symlink():
        cfg=at(RECOVERY_PENDING);stage=cfg.get("recovery")
        if not isinstance(stage,dict) or cfg["base"]!=base or stage.get("account")!=account.lower() or stage.get("dbid")!=dbid:raise Failure("RECOVERY_CHECKPOINT_TARGET_MISMATCH")
    else:
        cfg={"base":base,"device_key":secrets.token_hex(32),"client_secret":secrets.token_hex(32),"pair":secrets.token_hex(32),
             "recovery":{"account":account.lower(),"dbid":dbid,"previous":r["pair_hash"],
                         **{k:r[k] for k in ("key_revision","key_hash","key_expires","revision","generation",*LIMITS)}}}
        stage_recovery(cfg)
    next_hash=digest(cfg["pair"])
    code,state=recovery_maintenance(public,cfg)
    if r["pair_hash"]==next_hash and code==404:
        # Final upload already propagated (e.g. response lost); finish without redeploy.
        return recovery_finish(admin,public,root,dbid,cfg)
    if state is None:
        # Only the original state permits a maintenance upload; never roll back
        # to maintenance if the reset committed and final deployment is uncertain.
        if code!=401 or r["pair_hash"]==next_hash:raise Failure("RECOVERY_DEPLOYMENT_PENDING_RETRY")
        recovery_invariants(r,cfg,False)
        data,kind=multipart(cfg,dbid,RECOVERY_WORKER)
        admin.api("PUT",script,data,kind)
        for i in range(5):
            code,state=recovery_maintenance(public,cfg)
            if state is not None:break
            if i<4:time.sleep(2)
        if state!="locked":raise Failure("RECOVERY_MAINTENANCE_PENDING_RETRY")
    if state=="locked":
        r=recovery_snapshot(admin,root,dbid);recovery_invariants(r,cfg,False)
        if recovery_maintenance(public,cfg,True)[1]!="reset":raise Failure("RECOVERY_RESET_PENDING_RETRY")
    elif state!="reset":raise Failure("RECOVERY_MAINTENANCE_NOT_VERIFIED")
    r=recovery_snapshot(admin,root,dbid);recovery_invariants(r,cfg,True)
    data,kind=multipart(cfg,dbid)
    admin.api("PUT",script,data,kind)
    for i in range(5):
        code,state=recovery_maintenance(public,cfg)
        if code==404 and state is None:return recovery_finish(admin,public,root,dbid,cfg)
        if i<4:time.sleep(2)
    raise Failure("RECOVERY_FINAL_PENDING_RETRY")


def main():
    global TIMEOUT
    fd=None
    try:
        action=json.loads(sys.stdin.readline(131073))
        mode=action.get("mode")
        if mode not in ("status","auto","manual","install","local","inspect","policy_status","settings","revoke","probe","import","rotate_secret","key_status","key_rotate","key_revoke","cloud_status","cloud_start","cloud_extend","cloud_poll","cloud_stop","cloud_native_result","recover","local_commands"): raise Failure("INVALID_ACTION")
        TIMEOUT=action.get("timeout",20)
        if type(TIMEOUT) is not int or TIMEOUT not in (5,10,20,30): raise Failure("INVALID_TIMEOUT")
        # Local queue metadata is independent of network, private gateway
        # profile and deployment lock. No approval/execute mode is exposed.
        if mode=="local_commands":
            print(json.dumps(cloud_engine().local_queue_summary()));return
        fd=os.open(LOCK,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1: raise Failure("UNSAFE_LOCK")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        client=Client(None)
        if mode=="recover":
            admin=Client(action.pop("token",None))
            try:out=recover_gateway(admin,client,action.get("account",""),action.get("base",""),action.get("confirm"))
            finally:admin.token=None
            print(json.dumps(out));return
        if RECOVERY_PENDING.exists() or RECOVERY_PENDING.is_symlink():raise Failure("GATEWAY_RECOVERY_PENDING")
        cfg=import_profile(client,action.get("profile")) if mode=="import" else read_config()
        if mode=="rotate_secret":
            admin=Client(action.pop("token",None))
            try: cfg=rotate_secret(admin,action.get("account",""),cfg)
            finally: admin.token=None
            out={"ok":True,**local_info(cfg)}
        elif ROTATION_PENDING.exists() or ROTATION_PENDING.is_symlink():
            raise Failure("CLIENT_ROTATION_PENDING")
        elif mode=="local" or mode=="import":
            out={"ok":True,**local_info(cfg)}
        elif mode in ("key_status","key_rotate","key_revoke"):
            if mode=="key_rotate":
                key_state=rotate_api_key(client,cfg,action.get("revision"),action.get("days"))
            elif mode=="key_revoke":
                revision=action.get("revision")
                if action.get("confirm")!="REVOKE" or type(revision) is not int or revision<0: raise Failure("CONFIRMATION_REQUIRED")
                key_state=key_management(client,cfg,"revoke",{"revision":revision,"confirm":"REVOKE"})
                if key_state["active"] or key_state["revision"]!=revision+1: raise Failure("KEY_REVOCATION_UNVERIFIED")
            else: key_state=key_management(client,cfg)
            out={"ok":True,**local_info(cfg),**key_state}
        elif mode=="cloud_status":
            out={"ok":True,**tool_management(client,cfg)}
        elif mode=="cloud_start":
            out=cloud_start(client,cfg,action)
        elif mode=="cloud_extend":
            out=cloud_extend(client,cfg,action)
        elif mode=="cloud_poll":
            out=cloud_poll(client,cfg,action)
        elif mode=="cloud_native_result":
            out=cloud_native_result(client,cfg,action)
        elif mode=="cloud_stop":
            out=cloud_stop(client,cfg,action)
        elif mode=="probe":
            out={"ok":True,"acknowledged":probe_once(client,cfg)}
        elif mode=="policy_status":
            # Device-key authenticated, read-only policy evidence. Pairing state
            # is independent and is still checked by inspect and mutation paths.
            out={"ok":True,**local_info(cfg),**management(client,cfg)}
        elif mode in ("inspect","settings","revoke"):
            cfg,state=check(client,cfg,"status")
            if mode=="settings":
                payload=action.get("settings")
                if not valid_policy(payload): raise Failure("INVALID_SETTINGS")
                managed=management(client,cfg,"settings",payload)
            elif mode=="revoke":
                if action.get("confirm")!="REVOKE": raise Failure("CONFIRMATION_REQUIRED")
                managed=management(client,cfg,"revoke",{"confirm":"REVOKE"})
            else: managed=management(client,cfg)
            state=status(client,cfg)
            out={"ok":True,**local_info(cfg),**managed,"state":state["state"],"seconds":state["seconds"]}
        else:
            if mode=="install":
                admin=Client(action.pop("token",None))
                try: install(admin,action.get("account",""),cfg)
                finally: admin.token=None
                mode="status"
            cfg,state=check(client,cfg,mode)
            out={"ok":True,"state":state["state"],"seconds":state["seconds"],**local_info(cfg),"client_secret":cfg["client_secret"],"pair":cfg["pair"] if state["state"]=="available" else ""}
    except Failure as exc: out={"ok":False,"error":str(exc)}
    except Exception: out={"ok":False,"error":"LOCAL_OR_NETWORK_ERROR"}
    finally:
        if fd is not None: os.close(fd)
    # A private pipe only. Diagnostic output excludes all credentials.
    print(json.dumps(out))
if __name__=="__main__": main()
