#!/usr/bin/env python3
"""V4.8 cloud relay: reuse scoped tool engine, separate cloud arm and command queue.
CLI: pending, approve ID, reject ID. Arming is exclusively the native UI path.
"""
import json, os, re, secrets, stat, sys, time
from pathlib import Path

# -I excludes the script directory; import only the app's bundled helper directory.
sys.path.insert(0,str(Path(__file__).resolve().parent))
import mca_full as full
import mca as core

# Preserve the owner's existing scoped notes/projects. Separate the lease and command
# queue so the cloud relay cannot reuse the tunnel's arm or approve a tunnel request.
core.LEASE=core.STATE/"cloud-lease.json"
full.QUEUE=core.STATE/"cloud-command-requests"
HEX=re.compile(r"[0-9a-f]{64}\Z")
NAMES={x["name"] for x in full.TOOLS if x["name"]!="mobile_ping"}
NATIVE={x["name"] for x in json.loads(Path(__file__).with_name("android_tools.json").read_text())}
NAMES.update(NATIVE)
MAX_RESULT=110000

def valid_session(value):
    return isinstance(value,str) and HEX.fullmatch(value) is not None

def load_lease():
    try:
        fd=os.open(core.LEASE,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>4096:
                raise core.ToolError("Unsafe cloud lease.")
            record=json.load(f)
        if not isinstance(record,dict) or not valid_session(record.get("session")) or not isinstance(record.get("tools"),list) or not all(isinstance(x,str) and x in NAMES for x in record["tools"]):
            raise core.ToolError("Invalid cloud lease.")
        if time.monotonic()>=record["monotonic_until"] or time.time()>=record["expires_at"]:raise core.ToolError("Cloud lease expired.")
        return record
    except (OSError,ValueError,KeyError,TypeError):raise core.ToolError("Cloud tools disarmed.") from None

original_lease_info=core.lease_info
def cloud_lease_info():
    try:load_lease()
    except core.ToolError:return {"armed":False,"seconds_remaining":0}
    return original_lease_info()
core.lease_info=cloud_lease_info

def local_arm(session,seconds,tools):
    if not valid_session(session) or type(seconds) is not int or seconds not in (60,180,300) or not isinstance(tools,list) or not tools or not all(isinstance(x,str) and x in NAMES for x in tools) or len(set(tools))!=len(tools):
        raise core.ToolError("Invalid local cloud arm.")
    full.init()
    # Never overwrite an already active lease (including a locally reviewed command).
    if cloud_lease_info()["armed"]:raise core.ToolError("Cloud lease already active.")
    tmp=core.STATE/(".cloud-lease-"+secrets.token_hex(8))
    try:
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as f:json.dump({"session":session,"tools":tools,"expires_at":time.time()+seconds,"monotonic_until":time.monotonic()+seconds},f)
        os.replace(tmp,core.LEASE)
    finally:tmp.unlink(missing_ok=True)

def local_stop(session):
    # Stop only the matching lease, never a newer arm.
    try:
        if load_lease()["session"]==session:core.disarm()
    except core.ToolError:pass

def validate_job(job,session):
    lease=load_lease()
    if lease["session"]!=session or not isinstance(job,dict) or set(job)!={"id","name","args","claim","session","expires"} or not all(valid_session(job.get(k)) for k in ("id","claim","session")) or job["session"]!=session or type(job["expires"]) is not int or not time.time()<job["expires"]<=time.time()+45:
        raise core.ToolError("Invalid or stale cloud job.")
    name=job["name"]
    if not isinstance(name,str) or name not in lease["tools"] or name not in NAMES:
        raise core.ToolError("Cloud tool not permitted.")
    return name

def dispatch(job,session):
    name=validate_job(job,session)
    if name in NATIVE:raise core.ToolError("Native tool requires the Android service.")
    # Validate again with the exact existing local registry, including scoped path and
    # command-specific constraints, independent of the Worker validation.
    if name in core.BY_NAME:core.validate(name,job["args"])
    else:full.validate(name,job["args"])
    core.require_armed()
    result=full.call(name,job["args"])
    if len(json.dumps(result,ensure_ascii=False).encode())>MAX_RESULT:
        result={"isError":True,"content":[{"type":"text","text":"Result exceeded the cloud size limit; inspect locally before retrying."}]}
    return result

def main():
    # No arm/serve action on this command-line entry point. Review must be on a local TTY.
    if len(sys.argv)<2 or sys.argv[1] not in ("pending","approve","reject"):
        print("Usage: cloud_tools.py pending | approve REQUEST_ID | reject REQUEST_ID",file=sys.stderr);return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Local interactive Termux required.",file=sys.stderr);return 2
    return full.main()
if __name__=="__main__":raise SystemExit(main())
