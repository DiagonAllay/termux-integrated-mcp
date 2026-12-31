#!/usr/bin/env python3
"""Apply only to unmodified Termux v0.118.3 source files; no network or publishing."""
import argparse
import hashlib
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parent
FILES={
 "app/src/main/AndroidManifest.xml":"992de637ff405080c32be805eecf2e3e0a35e3bc",
 "app/src/main/java/com/termux/app/TermuxActivity.java":"243e1709dc5f2a0f99fdc9216388306c24944142",
}
def blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def replace_once(data,old,new):
    if data.count(old)!=1:raise SystemExit("Unexpected source anchor; no edits applied.")
    return data.replace(old,new)
def apply(root):
    contents={}
    for name,sha in FILES.items():
        p=root/name
        data=p.read_bytes()
        if blob(data)!=sha:raise SystemExit(f"Source pin mismatch: {name}; no edits applied.")
        contents[name]=data.decode("utf-8")
    manifest,activity=FILES
    contents[manifest]=replace_once(contents[manifest],"    </application>",'''
        <!-- Integrated MCP UI and supervisor are intentionally not exported. -->
        <activity android:name=".app.mca.McaActivity" android:exported="false" />
        <service android:name=".app.mca.McaService" android:exported="false" />
    </application>''')
    contents[activity]=replace_once(contents[activity],
        "        menu.add(Menu.NONE, CONTEXT_MENU_REPORT_ID, Menu.NONE, R.string.action_report_issue);",
        "        menu.add(Menu.NONE, CONTEXT_MENU_REPORT_ID, Menu.NONE, R.string.action_report_issue);\n"
        '        if (android.os.Build.VERSION.SDK_INT >= 26) menu.add(Menu.NONE, 4812, Menu.NONE, "Termux MCP");')
    contents[activity]=replace_once(contents[activity],
        "    public boolean onContextItemSelected(MenuItem item) {",
        "    public boolean onContextItemSelected(MenuItem item) {\n"
        "        if (item.getItemId() == 4812) {\n"
        "            startActivity(new Intent(this, com.termux.app.mca.McaActivity.class));\n"
        "            return true;\n        }")
    assets=list((ROOT/"overlay").rglob("*"))
    for src in assets:
        if src.is_file() and "__pycache__" not in src.parts:
            dst=root/src.relative_to(ROOT/"overlay")
            if dst.exists():raise SystemExit(f"Overlay collision: {dst}; no edits applied.")
    for name,value in contents.items():(root/name).write_text(value,encoding="utf-8")
    for src in assets:
        if src.is_file() and "__pycache__" not in src.parts:
            dst=root/src.relative_to(ROOT/"overlay")
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
    print("Integrated source overlay applied; no APK built.")
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("termux_source",type=Path)
    apply(ap.parse_args().termux_source.resolve())
