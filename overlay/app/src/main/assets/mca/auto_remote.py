"""Private subprocess supervisor; stdin is the owner app's control pipe.
No unauthenticated local control server, model API key, or paid fallback.
"""
import fcntl
import json
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import mca_full as mca
from remote_mcp import Remote
from public_probe import PublicVerifier, verify_public

PORT = 17882
REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
URL = re.compile(r"https://[a-z0-9-]{1,63}\.trycloudflare\.com(?=\s|\||$)")
MIN_CLOUDFLARED = (2026, 10, 2)

def emit(**data):
    print(json.dumps(data, ensure_ascii=True), flush=True)

def version_ok(text):
    match = re.search(r"cloudflared version (\d+)\.(\d+)\.(\d+)", text)
    return bool(match and tuple(map(int, match.groups())) >= MIN_CLOUDFLARED)

def tunnel_url(line):
    found = URL.search(line)
    return found.group(0) if found else None

def end_process(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

def run(public_probe=None):
    verifier=None
    if public_probe is None:
        verifier=PublicVerifier(lambda message:emit(status="connecting",message=message))
        public_probe=verifier.check
    mca.init()
    # Exclusive process lock. Never alter a different running supervisor's lease.
    fd = os.open(mca.STATE / "supervisor.lock", os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        emit(status="busy", message="A supervisor is already running.")
        return 1
    proc = remote = None
    normal_stop = False
    commands = queue.Queue(32)
    stopping = threading.Event()
    def read_commands():
        for line in sys.stdin:
            if line.strip()=="stop": stopping.set()
            try: commands.put(line.strip(), timeout=0.2)
            except queue.Full: stopping.set(); break
        stopping.set()
    def stop_signal(*_):
        stopping.set()
    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)
    threading.Thread(target=read_commands,daemon=True).start()
    stage="checking installed cloudflared"
    try:
        mca.disarm()
        prefix=Path(os.environ["PREFIX"])
        executable=prefix/"bin/cloudflared"
        if not executable.is_file():
            emit(status="dependency_missing", message="Install python and cloudflared.")
            return 1
        version=subprocess.run([str(executable),"--version"],capture_output=True,text=True,timeout=10)
        if version.returncode or not version_ok(version.stdout+version.stderr):
            emit(status="dependency_missing",message="Update cloudflared to a supported security release (2026.10.2 or later).")
            return 1
        # Own the origin socket before starting the tunnel. Reject all requests until ready.
        stage="opening local MCP listener"
        configured=os.environ.get("MCA_ALLOWED_TOOLS")
        allowed=None if configured is None else set(configured.split(","))
        arm_minutes=int(os.environ.get("MCA_ARM_MINUTES","5"))
        if arm_minutes not in (1,3,5): raise ValueError("Invalid local arm duration.")
        remote=Remote("https://invalid.invalid",REDIRECT,allowed_tools=allowed)
        remote.active=False
        remote.start(PORT)
        stage="requesting temporary tunnel"
        emit(status="connecting",message="Local MCP listener ready. Requesting temporary HTTPS tunnel (up to 90 seconds).")
        proc=subprocess.Popen([str(executable),"tunnel","--url",f"http://127.0.0.1:{PORT}","--no-autoupdate"],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,
            cwd=str(mca.STATE))
        urls=queue.Queue(1)
        def drain():
            for line in proc.stdout:
                u=tunnel_url(line)
                if u:
                    try: urls.put_nowait(u)
                    except queue.Full: pass
        threading.Thread(target=drain,daemon=True).start()
        until=time.monotonic()+90
        base=None
        while not stopping.is_set() and proc.poll() is None and time.monotonic()<until:
            try: base=urls.get(timeout=.25);break
            except queue.Empty: pass
        if not base:
            code=proc.poll()
            message=("Startup cancelled." if stopping.is_set() else
                     f"Cloudflared exited {code} before returning an endpoint." if code is not None else
                     "Timed out after 90 seconds waiting for the temporary tunnel endpoint.")
            emit(status="stopped" if stopping.is_set() else "tunnel_failed",message=message)
            return 1
        remote.base=base
        remote.resource=base+"/mcp"
        remote.active=True
        stage="verifying public HTTPS and authentication"
        emit(status="connecting",message="Temporary endpoint received. Checking public HTTPS and unauthenticated denial (up to 75 seconds).")
        verified=False
        deadline=time.monotonic()+75
        while not stopping.is_set() and proc.poll() is None and time.monotonic()<deadline:
            if public_probe(base) and not stopping.is_set() and proc.poll() is None:
                verified=True
                break
            if verifier:
                emit(status="connecting",message="Public check: "+verifier.last.replace("_"," ")+". Retrying safely.")
            stopping.wait(2)
        if not verified:
            code=proc.poll()
            message=("Startup cancelled." if stopping.is_set() else
                     f"Cloudflared exited {code} during public verification." if code is not None else
                     ("Public verification failed: "+verifier.last.replace("_"," ")+". Closed safely." if verifier else "Public HTTPS/authentication check failed. Closed safely."))
            emit(status="stopped" if stopping.is_set() else "tunnel_failed",message=message)
            return 1
        stage="creating local pairing credentials"
        pair=remote.new_pair()
        def status():
            info=remote.details()
            return dict(status="ready",**info,pairing_code=pair if info["pair_expires_in"] else "",
                        **mca.core.lease_info(),tools=len(remote.tools),arm_minutes=arm_minutes,
                        public_https_verified=True,
                        message=("Public HTTPS verified via "+verifier.route+". Pair in ChatGPT and verify authenticated tool use." if verifier else "Public HTTPS verified. Pair in ChatGPT and verify authenticated tool use."))
        emit(**status())
        stage="serving authenticated MCP"
        while not stopping.is_set() and proc.poll() is None:
            try: cmd=commands.get(timeout=1)
            except queue.Empty:
                emit(**status())
                continue
            if cmd=="stop": break
            if cmd=="pair": pair=remote.new_pair()
            elif cmd=="arm": mca.arm(arm_minutes)
            elif cmd=="disarm": mca.disarm()
            elif cmd!="status": continue
            emit(**status())
        code=proc.poll()
        if not stopping.is_set() and code is not None:
            emit(status="tunnel_failed",message=f"Cloudflared exited {code}. Connection closed safely.")
            return 1
        normal_stop = True
        emit(status="stopped",message="Connection closing.")
        return 0
    except (OSError,ValueError,KeyError,subprocess.SubprocessError,mca.ToolError) as error:
        emit(status="error",message=f"Failed while {stage} ({type(error).__name__}). No connection confirmed.")
        return 1
    finally:
        if remote: remote.active=False
        mca.disarm()
        if remote: remote.stop()
        end_process(proc)
        os.close(fd)
        if normal_stop: emit(status="closed",message="Remote session closed; disarmed.")


if __name__=="__main__":
    raise SystemExit(run())
