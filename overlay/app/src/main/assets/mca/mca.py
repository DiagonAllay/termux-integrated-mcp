#!/usr/bin/env python3
"""Mobile Control Adapter V1: dependency-free, local MCP stdio endpoint."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import time
import uuid

VERSION = "0.1.0"
PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
LATEST = "2025-11-25"
MAX_NOTE = 16 * 1024
MAX_LINE = 128 * 1024
MAX_OUT = 4096
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\.txt\Z")
DIAGNOSTICS = ("python_version", "kernel", "disk_free", "uptime")
STATE = Path(os.environ.get("MCA_STATE_DIR", str(Path.home() / ".mobile-control-adapter")))
WORK = STATE / "workspace"
LEASE = STATE / "lease.json"
AUDIT = STATE / "audit.jsonl"

class ToolError(Exception):
    pass

def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def state_init():
    for p in (STATE, WORK):
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
        if p.is_symlink() or not p.is_dir() or p.stat().st_uid != os.getuid():
            raise ToolError("State directory must be an owner-controlled real directory.")
        p.chmod(0o700)

def lease_info():
    try:
        if LEASE.is_symlink():
            return {"armed": False, "seconds_remaining": 0}
        data = json.loads(LEASE.read_text())
        remaining = max(0, int(float(data["expires_at"]) - time.time()))
        return {"armed": remaining > 0, "seconds_remaining": remaining}
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return {"armed": False, "seconds_remaining": 0}

def require_armed():
    if not lease_info()["armed"]:
        raise ToolError("Disarmed or lease expired. Owner must arm locally.")

def arm(minutes):
    state_init()
    if not 1 <= minutes <= 60:
        raise ToolError("Arm duration must be 1–60 minutes.")
    tmp = STATE / (".lease-" + secrets.token_hex(8))
    try:
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"expires_at": time.time() + minutes * 60}, f)
        os.replace(tmp, LEASE)
    finally:
        tmp.unlink(missing_ok=True)
    return lease_info()

def disarm():
    state_init()
    LEASE.unlink(missing_ok=True)
    return lease_info()

def audit(name, success, request_uid):
    # No arguments, tool output, tokens or private file contents in audit.
    try:
        state_init()
        if AUDIT.is_symlink():
            return
        if AUDIT.exists() and AUDIT.stat().st_size >= 256 * 1024:
            os.replace(AUDIT, STATE / "audit.previous.jsonl")
        fd = os.open(AUDIT, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps({"time": stamp(), "id": request_uid, "tool": name,
                                "success": success}) + "\n")
    except OSError:
        print("MCA audit unavailable", file=sys.stderr)

def bounded_run(argv, timeout=8):
    try:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                              shell=False, timeout=timeout, cwd=WORK)
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Command timed out; no success confirmed.") from exc
    except OSError as exc:
        raise ToolError("Local command unavailable.") from exc
    def decode(x):
        return x[:MAX_OUT].decode("utf-8", errors="replace")
    return {"exit_code": proc.returncode, "stdout": decode(proc.stdout),
            "stderr": decode(proc.stderr),
            "truncated": len(proc.stdout)>MAX_OUT or len(proc.stderr)>MAX_OUT}

def is_termux():
    prefix = os.environ.get("PREFIX", "")
    return bool("/com.termux/" in prefix and Path(prefix).is_dir())

def status():
    result = {"version": VERSION, "time": stamp(), **lease_info(), "termux_detected": is_termux(),
              "transport": "stdio", "battery_tool_available": shutil.which("termux-battery-status") is not None,
              "tunnel_client_on_path": shutil.which("tunnel-client") is not None}
    if result["armed"]:
        result.update({"platform": platform.system(), "architecture": platform.machine(),
                       "python": platform.python_version()})
    return result

def note_path(name):
    if not isinstance(name, str) or NAME.fullmatch(name) is None:
        raise ToolError("Provide a flat .txt filename, maximum 67 characters; no path components.")
    state_init()
    return WORK / name

def write_note(name, content):
    path = note_path(name)
    data = content.encode("utf-8")
    if len(data) > MAX_NOTE:
        raise ToolError("Note exceeds 16 KiB.")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except FileExistsError as exc:
        raise ToolError("File exists. V1 will not overwrite it.") from exc
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return {"filename": name, "bytes": len(data), "created": True}

def read_note(name):
    path = note_path(name)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ToolError("Not a regular file.")
            data = f.read(MAX_NOTE + 1)
    except OSError as exc:
        raise ToolError("Note missing or not a regular accessible file.") from exc
    if len(data) > MAX_NOTE:
        raise ToolError("Note exceeds 16 KiB.")
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError("Note is not UTF-8.") from exc
    return {"filename": name, "bytes": len(data), "text": content}

def list_notes():
    state_init()
    entries = []
    for p in sorted(WORK.iterdir()):
        if NAME.fullmatch(p.name) and p.is_file() and not p.is_symlink():
            entries.append({"filename": p.name, "bytes": p.stat().st_size})
        if len(entries) >= 200:
            return {"notes": entries, "limit_reached": True}
    return {"notes": entries, "limit_reached": False}

def diagnostic(task):
    commands = {
        "python_version": [sys.executable, "--version"],
        "kernel": ["uname", "-srm"],
        "disk_free": ["df", "-h", str(WORK)],
        "uptime": ["uptime"],
    }
    if task not in commands:
        raise ToolError("Diagnostic is not allowlisted.")
    state_init()
    cmd = commands[task]
    executable = cmd[0] if os.path.isabs(cmd[0]) else shutil.which(cmd[0])
    if not executable:
        raise ToolError("Diagnostic executable unavailable.")
    result = bounded_run([executable, *cmd[1:]])
    if result["exit_code"] != 0:
        raise ToolError("Diagnostic returned nonzero exit status: " + str(result["exit_code"]))
    return {"diagnostic": task, **result}

def battery():
    exe = shutil.which("termux-battery-status")
    if not exe:
        raise ToolError("Optional Termux:API battery integration is unavailable.")
    result = bounded_run([exe])
    if result["exit_code"] != 0 or result["truncated"]:
        raise ToolError("Battery command did not return a complete successful result.")
    try:
        data = json.loads(result["stdout"])
        return {k: data[k] for k in ("percentage", "status", "plugged", "health") if k in data}
    except (TypeError, ValueError) as exc:
        raise ToolError("Battery command did not return valid JSON.") from exc

def schema(properties=None, required=()):
    return {"type":"object", "properties":properties or {}, "required":list(required),
            "additionalProperties":False}

def spec(name, description, inputs, read_only):
    return {"name":name,"description":description,"inputSchema":inputs,
            "annotations":{"readOnlyHint":read_only,"destructiveHint":False,
                           "idempotentHint":read_only,"openWorldHint":False}}

TEXT = {"type":"string"}
FILE = {"type":"string","pattern":NAME.pattern.replace("\\Z","$"),"maxLength":67}
TOOLS = [
    spec("mobile_ping", "Verify the MCP round trip by returning an optional nonce. No device data.", schema({"nonce": {"type":"string","maxLength":128}}), True),
    spec("mobile_status", "Inspect adapter version, connection lease and available integrations.", schema(), True),
    spec("mobile_run_diagnostic", "Execute one fixed, allowlisted local diagnostic; no shell or arbitrary arguments.", schema({"task":{"type":"string","enum":list(DIAGNOSTICS)}}, ("task",)), True),
    spec("mobile_list_notes", "List text notes only in the adapter's isolated private workspace.", schema(), True),
    spec("mobile_read_note", "Read an existing UTF-8 note from the isolated workspace.", schema({"filename":FILE}, ("filename",)), True),
    spec("mobile_create_note", "Create a new UTF-8 note in the adapter workspace, never overwrite.", schema({"filename":FILE,"text":{"type":"string","maxLength":MAX_NOTE}}, ("filename","text")), False),
    spec("mobile_battery_status", "Read bounded battery status if optional Termux:API is installed and operational.", schema(), True),
]
BY_NAME = {x["name"]: x for x in TOOLS}

def validate(name, args):
    if name not in BY_NAME:
        raise ToolError("Unknown tool.")
    s = BY_NAME[name]["inputSchema"]
    if not isinstance(args, dict) or set(args) - set(s["properties"]) or not set(s["required"]) <= set(args):
        raise ToolError("Invalid or unexpected tool arguments.")
    for k,v in args.items():
        p = s["properties"][k]
        if not isinstance(v, str) or len(v) > p.get("maxLength",MAX_NOTE) or ("enum" in p and v not in p["enum"]):
            raise ToolError("Invalid tool argument: " + k)
        if k == "filename" and NAME.fullmatch(v) is None:
            raise ToolError("Invalid filename.")

def execute(name, args):
    validate(name,args)
    if name == "mobile_ping":
        return {"pong": True, "nonce": args.get("nonce",""), "time": stamp(), "version": VERSION}
    if name == "mobile_status":
        return status()
    require_armed()
    if name == "mobile_run_diagnostic": return diagnostic(args["task"])
    if name == "mobile_list_notes": return list_notes()
    if name == "mobile_read_note": return read_note(args["filename"])
    if name == "mobile_create_note": return write_note(args["filename"],args["text"])
    if name == "mobile_battery_status": return battery()
    raise ToolError("Unsupported tool.")

def call(name,args):
    uid = uuid.uuid4().hex[:12]
    ok = False
    try:
        data = execute(name,args)
        ok = True
        result = {"ok": True, "request_id":uid, "data":data}
    except (ToolError, OSError, UnicodeError) as exc:
        # OSError/Unicode errors could contain local paths. Avoid leaking them.
        result = {"ok": False, "request_id":uid,
                  "error":str(exc) if isinstance(exc,ToolError) else "Local operation failed."}
    finally:
        audit(name if isinstance(name,str) and name in BY_NAME else "unknown", ok, uid)
    return {"content":[{"type":"text","text":json.dumps(result,ensure_ascii=False)}],
            "isError":not ok}

def response(i,result=None,error=None):
    out = {"jsonrpc":"2.0","id":i}
    if error is not None: out["error"] = error
    else: out["result"] = result
    return out

def rpc_error(i,code,message):
    return response(i,error={"code":code,"message":message})

def serve():
    state_init()
    initialized = False
    while True:
        raw = sys.stdin.buffer.readline(MAX_LINE+1)
        if not raw: break
        if len(raw)>MAX_LINE:
            # Stop rather than process a fragmented, oversized message.
            print("MCA oversized input; session closed", file=sys.stderr)
            break
        try:
            msg = json.loads(raw)
        except (ValueError, UnicodeError):
            out = rpc_error(None,-32700,"Parse error")
        else:
            if not isinstance(msg,dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"),str):
                out = rpc_error(msg.get("id") if isinstance(msg,dict) else None,-32600,"Invalid request")
            elif "id" not in msg:
                if msg["method"] == "notifications/initialized":
                    initialized = True
                continue
            else:
                ident = msg["id"]
                method = msg["method"]
                params = msg.get("params",{})
                if not isinstance(params,dict):
                    out = rpc_error(ident,-32602,"Invalid params")
                elif method == "initialize":
                    protocol = params.get("protocolVersion")
                    out = response(ident,{"protocolVersion":protocol if isinstance(protocol,str) and protocol in PROTOCOLS else LATEST,
                                         "capabilities":{"tools":{"listChanged":False}},
                                         "serverInfo":{"name":"mobile-control-adapter","version":VERSION},
                                         "instructions":"Only fixed diagnostics and isolated notes. Owner must locally arm control; no arbitrary shell."})
                elif method == "ping":
                    out = response(ident,{})
                elif not initialized:
                    out = rpc_error(ident,-32002,"Session not initialized")
                elif method == "tools/list":
                    out = response(ident,{"tools":TOOLS})
                elif method == "tools/call":
                    name = params.get("name")
                    if not isinstance(name,str):
                        out = rpc_error(ident,-32602,"Invalid tool name")
                    else:
                        out = response(ident,call(name,params.get("arguments",{})))
                else:
                    out = rpc_error(ident,-32601,"Method not found")
        print(json.dumps(out,ensure_ascii=False,separators=(",",":")),flush=True)

def doctor():
    state_init()
    result = {"adapter":VERSION,"python":platform.python_version(),"termux_detected":is_termux(),
              "os":platform.system(),"architecture":platform.machine(),"local_workspace_writable":os.access(WORK,os.W_OK),
              "tunnel_client_found":bool(shutil.which("tunnel-client")),
              "termux_api_battery_found":bool(shutil.which("termux-battery-status")),
              "tunnel_client_runtime":"not installed or not on PATH",
              "live_chatgpt_connection":"not tested by doctor"}
    if result["tunnel_client_found"]:
        try:
            p = bounded_run([shutil.which("tunnel-client"),"--version"])
            result["tunnel_client_runtime"] = "version probe exited " + str(p["exit_code"])
            result["tunnel_client_version_output"] = p["stdout"] or p["stderr"]
        except ToolError as e:
            result["tunnel_client_runtime"] = str(e)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    p = parser.add_subparsers(dest="action",required=True)
    p.add_parser("serve")
    p.add_parser("doctor")
    p.add_parser("status")
    p.add_parser("disarm")
    a = p.add_parser("arm"); a.add_argument("--minutes",type=int,default=15)
    args = parser.parse_args()
    try:
        if args.action == "serve": serve(); return 0
        state_init()
        if args.action == "arm": data=arm(args.minutes)
        elif args.action=="disarm": data=disarm()
        elif args.action=="doctor": data=doctor()
        else: data=status()
        print(json.dumps(data,indent=2))
        return 0
    except (ToolError,OSError) as exc:
        print("MCA: "+str(exc),file=sys.stderr); return 1

if __name__=="__main__":
    raise SystemExit(main())
