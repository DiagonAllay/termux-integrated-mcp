#!/usr/bin/env python3
"""Inspect APK package identity, Android bridge declarations, ABI and exact bundled sources."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "overlay/app/src/main/assets/mca"

def verify(apk, aapt):
    badging = subprocess.check_output([aapt, "dump", "badging", str(apk)], text=True)
    if not re.search(r"^package: name='com\.termux' ", badging, re.M):
        raise ValueError("Unexpected APK package name.")
    if not re.search(r"^package: name='com\.termux' versionCode='1020' versionName='0\.118\.3-mca\.4\.9\.8'", badging, re.M):
        raise ValueError("Expected V4.9.8 version and incremented update code.")
    if not re.search(r"^native-code: 'arm64-v8a'\s*$", badging, re.M):
        raise ValueError("Expected ARM64-only ABI split.")
    manifest = subprocess.check_output([aapt, "dump", "xmltree", str(apk), "AndroidManifest.xml"], text=True)
    # Inspect attributes of each component, independent of aapt attribute order.
    blocks = re.split(r"(?m)^\s*E: ", manifest)[1:]
    for cls, kind in (("McaActivity","activity"),("McaPairingActivity","activity"),("McaDashboardActivity","activity"),("McaTestCredentialsActivity","activity"),("McaProofService","service"),("McaBootReceiver","receiver"),("McaService","service")):
        candidates = []
        for block in blocks:
            if not block.startswith(kind+" "): continue
            if any(re.search(r'android:name[^\n]*"(?:com\.termux)?\.app\.mca\.'+cls+r'"', line) for line in block.splitlines()):
                candidates.append(block)
        if len(candidates) != 1 or not re.search(r"android:exported[^\n]*(?:0x0+|false)(?:\s|$)", candidates[0]):
            raise ValueError("Missing verified nonexported component: "+cls)
    android=[b for b in blocks if b.startswith("service ") and 'McaAndroidService"' in b]
    if len(android)!=1 or "android.permission.BIND_ACCESSIBILITY_SERVICE" not in android[0]:
        raise ValueError("Missing system-protected Accessibility service")
    # AGP may shrink resource ZIP paths. Resolve the actual path from the table.
    aapt2 = str(Path(aapt).with_name("aapt2"))
    resources = subprocess.check_output([aapt2,"dump","resources",str(apk)],text=True)
    match = re.search(r"(?m)^\s*resource (0x[0-9a-f]+) id/mca_open_button\s*$",resources)
    layouts = re.search(r"(?m)^[ \t]*resource 0x[0-9a-f]+ layout/activity_termux[ \t]*\n((?:(?![ \t]*(?:resource|type|Package)\b)[^\n]*\n)+)",resources)
    if not match or not layouts:
        raise ValueError("MCP navigation resources missing.")
    paths = re.findall(r"\(file\) (res/[^ \n]+\.xml)",layouts.group(1))
    if not paths:
        raise ValueError("Terminal layout path not found.")
    resource_id = match.group(1)
    for path in paths:
        layout = subprocess.check_output([aapt,"dump","xmltree",str(apk),path],text=True)
        if not re.search(r'android:text[^\n]*"MCP"',layout) or resource_id not in layout:
            raise ValueError("Visible MCP navigation button missing from Terminal layout.")
    with zipfile.ZipFile(apk) as z:
        names=z.namelist()
        if len(names)!=len(set(names)): raise ValueError("Duplicate APK entries.")
        for library in ("libtermux-bootstrap.so","libtermux.so"):
            name="lib/arm64-v8a/"+library
            if name not in names: raise ValueError("Native Termux component missing: "+library)
            with z.open(name) as elf: header=elf.read(64)
            if len(header)!=64 or header[:6]!=b"\x7fELF\x02\x01" or int.from_bytes(header[18:20],"little")!=183:
                raise ValueError("Native component is not AArch64 ELF64: "+library)
        dex_paths=[n for n in names if re.fullmatch(r"classes\d*\.dex",n)]
        if not dex_paths: raise ValueError("No DEX.")
        for marker in ("Termux MCA · V4.9.8","One-time connection test","Show private pairing code","Screenshots allowed on normal pages;","public_probe.py","gateway_pair.py","MCA_LOCAL_SETTINGS_V1","MCA_ALLOWED_TOOLS","MCA_ARM_MINUTES","API key authentication","Private API key","Cloudflare tools","Arm selected session","Include Android interaction","All supported apps","Recover existing gateway","Refresh pending commands","Extend active session","Full direct command execution","Arm direct commands","LOCAL_DIRECT_ARM","cloud_extend","Copy review command & open terminal","local_commands","gateway_recovery_worker.mjs","Approve once","android_read_screen","Configuration guide","Settings and relationships","Check gateway readiness","Fresh one-use Android snapshot","Next necessary controls","policy_status","Page status"):
            if not any(marker.encode("utf-8") in z.read(n) for n in dex_paths):
                raise ValueError("Missing compiled integration marker: "+marker)
        for p in sorted(list(ASSETS.glob("*.py"))+list(ASSETS.glob("*.mjs"))+list(ASSETS.glob("*.json"))):
            item="assets/mca/"+p.name
            data=z.read(item)
            if data!=p.read_bytes(): raise ValueError("Bundled source mismatch: "+item)
            print(f"{item}: {hashlib.sha256(data).hexdigest()}")
        # Verify CRCs of all entries, not just the bridge.
        if z.testzip() is not None: raise ValueError("APK archive CRC failure.")
    print("Verified package, ARM64 native terminal/bootstrap, nonexported bridge and exact Python assets.")

if __name__=="__main__":
    verify(Path(sys.argv[1]),sys.argv[2])
