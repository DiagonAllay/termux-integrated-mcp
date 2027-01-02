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
 "app/src/main/res/layout/activity_termux.xml":"c30354ef9c9e608193836ecfa4439bef5a1454c9",
 "app/build.gradle":"386c5682b3799458bf00077850ababf934c9110a",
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
    manifest,activity,layout,gradle=FILES
    contents[gradle]=replace_once(contents[gradle],"        versionCode 1002","        versionCode 1019")
    contents[manifest]=replace_once(contents[manifest],"    </application>",'''
        <!-- Integrated MCP UI and supervisor are intentionally not exported. -->
        <activity android:name=".app.mca.McaActivity" android:exported="false" />
        <activity android:name=".app.mca.McaPairingActivity" android:exported="false" />
        <activity android:name=".app.mca.McaDashboardActivity" android:exported="false" />
        <activity android:name=".app.mca.McaTestCredentialsActivity" android:exported="false" android:excludeFromRecents="true" />
        <service android:name=".app.mca.McaAndroidService" android:exported="true"
            android:label="Termux MCA · Android interaction"
            android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE">
            <intent-filter><action android:name="android.accessibilityservice.AccessibilityService" /></intent-filter>
            <meta-data android:name="android.accessibilityservice" android:resource="@xml/mca_android_accessibility" />
        </service>
        <service android:name=".app.mca.McaProofService" android:exported="false" />
        <receiver android:name=".app.mca.McaBootReceiver" android:exported="false">
            <intent-filter><action android:name="android.intent.action.BOOT_COMPLETED" /></intent-filter>
        </receiver>
        <service android:name=".app.mca.McaService" android:exported="false" />
    </application>''')
    contents[manifest]=replace_once(contents[manifest],"</manifest>",'    <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />\n</manifest>')
    contents[activity]=replace_once(contents[activity],
        "        menu.add(Menu.NONE, CONTEXT_MENU_REPORT_ID, Menu.NONE, R.string.action_report_issue);",
        "        menu.add(Menu.NONE, CONTEXT_MENU_REPORT_ID, Menu.NONE, R.string.action_report_issue);\n"
        '        if (android.os.Build.VERSION.SDK_INT >= 26) menu.add(Menu.NONE, 4812, Menu.NONE, "Termux MCP");')
    contents[activity]=replace_once(contents[activity],
        "    public boolean onContextItemSelected(MenuItem item) {",
        "    public boolean onContextItemSelected(MenuItem item) {\n"
        "        if (item.getItemId() == 4812) {\n"
        "            startActivity(new Intent(this, com.termux.app.mca.McaDashboardActivity.class));\n"
        "            return true;\n        }")
    # Visible terminal-native navigation; the control activity remains nonexported.
    contents[layout]=replace_once(contents[layout],
        '        <androidx.drawerlayout.widget.DrawerLayout',
        """        <Button
            android:id="@+id/mca_open_button"
            android:layout_width="84dp"
            android:layout_height="40dp"
            android:layout_alignParentTop="true"
            android:layout_alignParentEnd="true"
            android:text="MCP"
            android:textAllCaps="false"
            android:contentDescription="Open Termux MCP controls" />

        <androidx.drawerlayout.widget.DrawerLayout""")
    contents[layout]=replace_once(contents[layout],
        '            android:layout_alignParentTop="true"\n            android:layout_above="@+id/terminal_toolbar_view_pager"',
        '            android:layout_below="@id/mca_open_button"\n            android:layout_above="@+id/terminal_toolbar_view_pager"')
    contents[activity]=replace_once(contents[activity],
        "        setContentView(R.layout.activity_termux);",
        "        setContentView(R.layout.activity_termux);\n"
        "        View mcaButton = findViewById(R.id.mca_open_button);\n"
        "        if (android.os.Build.VERSION.SDK_INT >= 26) {\n"
        "            mcaButton.setOnClickListener(v -> startActivity(new Intent(this, com.termux.app.mca.McaDashboardActivity.class)));\n"
        "        } else mcaButton.setVisibility(View.GONE);")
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
