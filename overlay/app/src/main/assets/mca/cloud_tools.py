#!/usr/bin/env python3
"""V4.8 cloud relay: reuse scoped tool engine, separate cloud arm and command queue.
CLI: pending, approve ID, reject ID. Arming is exclusively the native UI path.
"""
import fcntl, hashlib, json, os, re, secrets, stat, sys, time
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

def read_locked_lease(f):
    st=os.fstat(f.fileno())
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>4096:
        raise core.ToolError("Unsafe cloud lease.")
    record=json.load(f)
    if not isinstance(record,dict) or not valid_session(record.get("session")) or not valid_session(record.get("lease_nonce")) or not isinstance(record.get("tools"),list) or not all(isinstance(x,str) and x in NAMES for x in record["tools"]):
        raise core.ToolError("Invalid cloud lease.")
    if time.monotonic()>=record["monotonic_until"] or time.time()>=record["expires_at"]:raise core.ToolError("Cloud lease expired.")
    return record

def load_lease():
    try:
        fd=os.open(core.LEASE,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            fcntl.flock(f.fileno(),fcntl.LOCK_SH)
            return read_locked_lease(f)
    except (OSError,ValueError,KeyError,TypeError):raise core.ToolError("Cloud tools disarmed.") from None

def cloud_lease_id():
    # Immutable scope and random session identity, not mutable deadlines.
    # Re-arming creates a new session, and changing scope invalidates requests.
    record=load_lease()
    return hashlib.sha256(json.dumps({"session":record["session"],"lease_nonce":record["lease_nonce"],"tools":record["tools"]},
        sort_keys=True,separators=(",",":")).encode()).hexdigest()

full.lease_id=cloud_lease_id

def local_extend(session,expires_at,monotonic_until):
    """Refresh only the existing live inode after a verified device-side extension.
    O_RDWR without O_CREAT cannot resurrect a lease removed by Stop.
    All readers share the inode lock; a new session cannot be overwritten.
    """
    if not valid_session(session) or not time.time()<expires_at<=time.time()+300 or not time.monotonic()<monotonic_until<=time.monotonic()+300:
        raise core.ToolError("Invalid local extension.")
    try:
        fd=os.open(core.LEASE,os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"r+b") as f:
            fcntl.flock(f.fileno(),fcntl.LOCK_EX)
            record=read_locked_lease(f)
            if record["session"]!=session:raise core.ToolError("Cloud session changed.")
            record["expires_at"]=max(record["expires_at"],expires_at)
            record["monotonic_until"]=max(record["monotonic_until"],monotonic_until)
            f.seek(0);f.write(json.dumps(record).encode());f.truncate();f.flush();os.fsync(f.fileno())
            if os.fstat(f.fileno()).st_nlink!=1:raise core.ToolError("Cloud lease stopped.")
        current=load_lease()
        if current["session"]!=session:raise core.ToolError("Cloud session changed.")
        return max(0,int(min(current["expires_at"]-time.time(),current["monotonic_until"]-time.monotonic())))
    except (OSError,ValueError,KeyError,TypeError):raise core.ToolError("Cloud extension not stored.") from None

def cloud_lease_info():
    try:
        record=load_lease()
        remaining=max(0,int(min(record["expires_at"]-time.time(),record["monotonic_until"]-time.monotonic())))
        return {"armed":remaining>0,"seconds_remaining":remaining}
    except core.ToolError:return {"armed":False,"seconds_remaining":0}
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
        with os.fdopen(fd,"w") as f:json.dump({"session":session,"lease_nonce":secrets.token_hex(32),"tools":tools,"expires_at":time.time()+seconds,"monotonic_until":time.monotonic()+seconds},f)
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

def local_queue_summary():
    """Local dashboard only: metadata from the same queue/lease as the CLI.
    Never include argv, reasons, output, credentials or lease IDs; no execution.
    The shared engine expires stale pending records under its existing lock.
    """
    with full.queue_lock():
        records=full.records()
        try:
            lease=load_lease()
            remaining=max(0,int(min(lease["monotonic_until"]-time.monotonic(),
                                     lease["expires_at"]-time.time())))
        except core.ToolError:
            remaining=0
        pending=[]
        recent=[]
        for rec in sorted(records,key=lambda r:r["created"],reverse=True):
            state=rec["state"]
            item={"id":rec["id"],"state":state}
            if state=="pending":
                # A final exact-lease check prevents a newly disarmed request
                # from appearing reviewable. Approval independently rechecks it.
                rec=full.expire_record(rec)
                item["state"]=rec["state"]
                if rec["state"]=="pending" and remaining>0:
                    item["seconds_remaining"]=max(0,min(remaining,int(rec["expires"]-time.time())))
                    pending.append(item)
                    continue
            if item["state"]!="pending" and len(recent)<8:
                recent.append(item)
        return {"ok":True,"lease_seconds":remaining,"pending":pending,"recent":recent}

def main():
    # No arm/serve action on this command-line entry point. Review must be on a local TTY.
    if len(sys.argv)<2 or sys.argv[1] not in ("pending","approve","reject"):
        print("Usage: cloud_tools.py pending | approve REQUEST_ID | reject REQUEST_ID",file=sys.stderr);return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Local interactive Termux required.",file=sys.stderr);return 2
    return full.main()
if __name__=="__main__":raise SystemExit(main())
