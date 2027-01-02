import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"))
import gateway_pair as g
import remote_mcp
class ProbeMock:
    def __init__(self,job): self.job=job; self.calls=[]
    def request(self,method,url,token,body):
        self.calls.append((url,body))
        if url.endswith("/poll"): return 200,{"job":self.job}
        return 200,{"ok":True}
class Dashboard(unittest.TestCase):
    def setUp(self):
        self.cfg=dict(base="https://termux-mca-gateway-0123456789abcdef.owner.workers.dev",client_secret="a"*64,device_key="b"*64,pair="c"*64)
    def test_probe_only_accepts_fixed_challenge(self):
        good={k:"d"*64 for k in ("id","challenge","claim")}
        mock=ProbeMock(good)
        self.assertTrue(g.probe_once(mock,self.cfg))
        self.assertEqual(len(mock.calls),2)
        mock=ProbeMock(dict(good,command="anything"))
        with self.assertRaisesRegex(g.Failure,"INVALID_PROBE_JOB"):g.probe_once(mock,self.cfg)
        self.assertEqual(len(mock.calls),1)
        self.assertFalse(g.probe_once(ProbeMock(None),self.cfg))
    def test_nonsecret_profile(self):
        out=json.dumps(g.local_info(self.cfg))
        for k in ("client_secret","device_key","pair"): self.assertNotIn(self.cfg[k],out)
    def test_policy_bounds(self):
        p=dict(revision=0,pair_seconds=7200,access_seconds=1800,refresh_seconds=86400,code_seconds=300,probe_enabled=1)
        self.assertTrue(g.valid_policy(p))
        for k,value in (("pair_seconds",7201),("probe_enabled",True),("revision",-1),("access_seconds",99999)):
            self.assertFalse(g.valid_policy(dict(p,**{k:value})))
        self.assertFalse(g.valid_policy(dict(p,tools_all=True)))
    def test_restricted_remote_dispatch(self):
        r=remote_mcp.Remote("https://proof.example","https://chatgpt.com/callback",allowed_tools={"mobile_ping"})
        # Issue a real test bearer through the existing OAuth machinery.
        from urllib.parse import urlsplit,parse_qs
        v="v"*43
        pair=r.new_pair()
        rid=r.authorize_request({"client_id":r.client,"redirect_uri":r.redirect,"response_type":"code","code_challenge_method":"S256","code_challenge":remote_mcp.pkce(v),"state":"s"})
        code=parse_qs(urlsplit(r.approve(rid,pair)).query)["code"][0]
        token=r.exchange({"client_id":r.client,"client_secret":r.secret,"grant_type":"authorization_code","code":code,"code_verifier":v,"redirect_uri":r.redirect})["access_token"]
        r.start(0)
        try:
            port=r.server.server_address[1]
            def rpc(method,params={}):
                req=Request("http://127.0.0.1:"+str(port)+"/mcp",data=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
                with urlopen(req) as response:return json.load(response)
            self.assertEqual([t["name"] for t in rpc("tools/list")["result"]["tools"]],["mobile_ping"])
            with patch.object(remote_mcp.mca,"call",side_effect=AssertionError("denied tool dispatched")):
                self.assertTrue(rpc("tools/call",{"name":"termux_request_command","arguments":{}})["result"]["isError"])
        finally:r.stop()
    def test_ambiguous_secret_rotation_recovers_without_second_upload(self):
        import secrets
        with tempfile.TemporaryDirectory() as d:
            config=Path(d)/"private.json"
            pending=Path(d)/"rotation.json"
            owner=self.cfg
            class Admin:
                token="t"*32
                puts=0
                current=owner["client_secret"]
                def api(self,method,path,data=None,content_type=None):
                    if method=="GET" and path.endswith("/workers/subdomain"):return {"subdomain":"owner"}
                    if method=="GET" and "/d1/database?name=" in path:return [{"name":"termux-mca-gateway-0123456789abcdef","uuid":"0"*36}]
                    if method=="POST" and path.endswith("/query"):return [{"success":True,"results":[{"marker":g.MARKER,"hash":g.digest(owner["pair"])}]}]
                    if method=="PUT" and path.endswith("/workers/scripts/termux-mca-gateway-0123456789abcdef"):
                        self.puts+=1;self.current=g.at(pending)["client_secret"]
                        raise g.Failure("NETWORK")
                    raise AssertionError((method,path))
            a=Admin()
            with patch.multiple(g,CONFIG=config,ROTATION_PENDING=pending,PENDING=Path(d)/"pair",REPAIR_PENDING=Path(d)/"repair"):
                g.save_config(owner)
                with patch.object(g,"status",return_value={"matches":True}),patch.object(g,"management",return_value={}),patch.object(g,"credential_matches",side_effect=lambda client,cfg:cfg["client_secret"]==a.current):
                    with self.assertRaisesRegex(g.Failure,"NETWORK"):g.rotate_secret(a,"0"*32,owner)
                    self.assertTrue(pending.exists());self.assertEqual(g.read_config(),owner)
                    new=g.rotate_secret(a,"0"*32,owner)
                    self.assertEqual(a.puts,1);self.assertFalse(pending.exists())
                    self.assertEqual(g.read_config(),new)
                    self.assertEqual(new["device_key"],owner["device_key"]);self.assertEqual(new["pair"],owner["pair"])
                    self.assertNotEqual(new["client_secret"],owner["client_secret"])
    def test_wrong_pair_import_leaves_profile_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.multiple(g,CONFIG=Path(d)/"private",PENDING=Path(d)/"pair",REPAIR_PENDING=Path(d)/"repair",ROTATION_PENDING=Path(d)/"rot"):
                g.save_config(self.cfg)
                new=dict(self.cfg,pair="f"*64)
                with patch.object(g,"check_identity"),patch.object(g,"status",return_value={"matches":False}):
                    with self.assertRaisesRegex(g.Failure,"PAIR_HASH_MISMATCH"):g.import_profile(None,new)
                self.assertEqual(g.read_config(),self.cfg)
    def test_native_settings_wired_to_supervisor_and_tool_registry(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main"
        java=(root/"java/com/termux/app/mca/McaService.java").read_text()
        self.assertIn('e.put("MCA_ALLOWED_TOOLS",config.allowedTools())',java)
        self.assertIn('e.put("MCA_ARM_MINUTES",Integer.toString(config.number("arm")))',java)
        prefs=(root/"java/com/termux/app/mca/McaSettings.java").read_text()
        import re
        names=set(re.findall(r'"([a-z]+_[a-z_]+)"',re.search(r'TOOLS=\{(.*?)\};',prefs).group(1)))
        self.assertEqual(names,{x["name"] for x in remote_mcp.mca.TOOLS})
    def test_test_view_is_bounded_and_local(self):
        root=Path(__file__).resolve().parents[1]
        java=root/"overlay/app/src/main/java/com/termux/app/mca"
        view=(java/"McaTestCredentialsActivity.java").read_text()
        manifest=(root/"apply-overlay.py").read_text()
        self.assertIn('McaTestCredentialsActivity" android:exported="false"',manifest)
        self.assertIn("MAX_REVEAL_MS=60000",view)
        self.assertIn('put("mode","status")',view)
        self.assertIn('if(!resumed||isFinishing()||isDestroyed())return',view)
        self.assertIn("remaining-1000",view)
        self.assertIn("onPause(){resumed=false;sealAndClose()",view)
        self.assertIn('details.setText("")',view)
        self.assertIn('t.setSaveEnabled(false)',view)
        self.assertEqual(view.count("clearFlags(WindowManager.LayoutParams.FLAG_SECURE)"),1)
        self.assertNotIn('optString("device_key")',view)
        self.assertNotIn('optString("token")',view)
        self.assertNotIn('putExtra',view)
        self.assertNotIn('ClipboardManager',view)
        for name in ("McaPairingActivity.java","McaDashboardActivity.java"):
            secure=(java/name).read_text()
            self.assertNotIn("clearFlags(WindowManager.LayoutParams.FLAG_SECURE)",secure)
    def test_normal_pages_capturable_but_code_dialog_secure(self):
        java=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        dashboard=(java/"McaDashboardActivity.java").read_text()
        pairing=(java/"McaPairingActivity.java").read_text()
        for source in (dashboard,pairing):
            self.assertNotIn("        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);",source)
        self.assertEqual(dashboard.count("d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE)"),3)
        recovery=dashboard.split("private void recoverGateway",1)[1].split("private void importProfile",1)[0]
        self.assertLess(recovery.index("FLAG_SECURE"),recovery.index("d.show()"))
        self.assertIn("TYPE_TEXT_VARIATION_PASSWORD",recovery)
        self.assertIn("setSaveEnabled(false)",recovery)
        self.assertIn('put("confirm","RECOVER")',recovery)
        self.assertIn('request("recover",input',recovery)
        self.assertIn('e.setText("")',recovery)
        key_dialog=dashboard.split("private void showAPIKey",1)[1].split("private void rotateSecret",1)[0]
        self.assertLess(key_dialog.index("FLAG_SECURE"),key_dialog.index("secret.setText(value)"))
        self.assertIn('result.remove("api_key")',dashboard)
        self.assertIn('secret.setText("")',key_dialog)
        self.assertIn("60000",key_dialog)
        self.assertEqual(pairing.count("d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE)"),2)
        self.assertIn('code.setText(ready?"••••••••••••••••":"No available code")',pairing)
        dialog=pairing.split("private void showCode(){",1)[1].split("private void showSetup(){",1)[0]
        self.assertLess(dialog.index("FLAG_SECURE"),dialog.index("secret.setText(value)"))
        self.assertLess(dialog.index("secret.setText(value)"),dialog.index("d.show()"))
        self.assertIn('secret.setText("")',dialog)
        self.assertIn("closeCodeDialog();code.setText",pairing)
        self.assertIn("busy=true;closeCodeDialog();current=null",pairing)
        self.assertIn("closeCodeDialog();current=null;expiresAt=0;render()",pairing)
    def test_unified_dashboard_routes_preserve_local_arm_boundary(self):
        source=(Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca/McaDashboardActivity.java").read_text()
        for route in ("home","connect","settings","session","commands","gateway","apikey","oauth","tools","service","network","policy","diag","backup"):
            self.assertIn('case "'+route+'":',source)
        session=source.split('private void show(String target)',1)[1].split('case "session":',1)[1].split('case "commands":',1)[0]
        self.assertIn('new String[]{"Choose method","API key","OAuth"}',session)
        self.assertIn('if(choice==0)',session)
        self.assertIn('confirmCloudArm(choice==1?"key":"oauth",sessionNative)',session)
        self.assertNotIn('McaProofService.startCloud',session)
        self.assertIn('arm.setEnabled(canConfigure)',session)
        self.assertIn('McaAndroidService.disarm();McaProofService.stop(this);',source)
        self.assertIn('private boolean sessionNative=false;',source)
        self.assertIn('private boolean nativeReadOnly=true;',source)
        self.assertIn('setPositiveButton(direct?"Arm direct commands":"Arm locally"',source)
        self.assertIn('McaAndroidService.validScope(this,chosenScope)',source)
        self.assertIn('McaProofService.startCloud(this,auth,chosenScope,chosenReadOnly,direct)',source)
    def test_cloud_command_queue_has_local_reader_and_terminal_boundary(self):
        root=Path(__file__).resolve().parents[1]
        ui=(root/"overlay/app/src/main/java/com/termux/app/mca/McaDashboardActivity.java").read_text()
        helper=(root/"overlay/app/src/main/assets/mca/gateway_pair.py").read_text()
        client=(root/"overlay/app/src/main/java/com/termux/app/mca/McaGatewayClient.java").read_text()
        self.assertIn('put("mode","local_commands")',ui)
        self.assertIn('home/.mobile-control-adapter',ui)
        self.assertIn('mca-pairing/cloud_tools.py',ui)
        self.assertIn('copy(commandCli()+" approve "+id);finish()',ui)
        self.assertIn('copy(commandCli()+" reject "+id);finish()',ui)
        self.assertIn('nextCommandRefresh=SystemClock.elapsedRealtime()+4000L',ui)
        self.assertIn('g!=generation||!"commands".equals(page)',ui)
        self.assertLess(helper.index('if mode=="local_commands"'),helper.index('fd=os.open(LOCK',helper.index('def main():')))
        self.assertIn('!"local_commands".equals(input.optString("mode"))',client)
        self.assertIn('cloud_engine().local_queue_summary()',helper)
    def test_direct_mode_is_explicit_local_opt_in_and_not_persisted(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        ui=(root/"McaDashboardActivity.java").read_text()
        svc=(root/"McaProofService.java").read_text()
        self.assertIn("private boolean sessionDirect=false;",ui)
        self.assertIn('setText("Full direct command execution")',ui)
        self.assertIn('direct?"Arm direct commands":"Arm locally"',ui)
        self.assertIn('config.bool("readonly")',ui)
        self.assertIn('sessionDirect=false;updateLive()',ui)
        self.assertIn('getBooleanExtra("direct_commands",false)',svc)
        self.assertIn('put("command_mode",directMode?"direct":"manual").put("direct_confirm",directMode?"LOCAL_DIRECT_ARM":"")',svc)
        self.assertIn('directActive=false;',svc)
        self.assertNotIn('direct_commands', (root/"McaBootReceiver.java").read_text())
        self.assertNotIn('direct_commands', (root/"McaSettings.java").read_text())
    def test_extension_is_owner_confirmed_and_same_session_only(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        ui=(root/"McaDashboardActivity.java").read_text()
        svc=(root/"McaProofService.java").read_text()
        self.assertIn('setPositiveButton("Extend locally"',ui)
        self.assertIn('McaProofService.requestExtension(target)',ui)
        self.assertIn('extensionTarget()!=expected',svc)
        self.assertIn('put("mode","cloud_extend").put("session",cloudSession).put("confirm","EXTEND")',svc)
        self.assertIn('if(activeCloud==this)activeCloud=null;extensionRequested=false',svc)
        self.assertIn('remaining<=300',svc)
        self.assertEqual(svc.count('extensionRequested=true'),1)
    def test_all_app_scope_stays_local_and_package_bound(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        ui=(root/"McaDashboardActivity.java").read_text()
        service=(root/"McaAndroidService.java").read_text()
        proof=(root/"McaProofService.java").read_text()
        self.assertIn('nativePackage=b?McaAppScope.ALL_APPS:""',ui)
        self.assertIn('McaAndroidService.scopeLabel(chosenScope)',ui)
        self.assertIn('McaAndroidService.validScope(this,androidPackage)',proof)
        self.assertIn('McaAppScope.permits(scope,pkg,p->validPackage(this,p))',service)
        self.assertIn('!scope.equals(packageScope)',service)
        self.assertIn('matches!=1||otherApplication||root==null',service)
        self.assertIn('n.isPassword()',service)
        self.assertIn('s.pkg.contentEquals(n.getPackageName()',service)
        self.assertIn('snapshotPackage=s.pkg',service)
        self.assertEqual(service.count('McaAppScope.sameTarget(snapshotPackage,s.pkg,fingerprint,s.digest)'),2)
        self.assertIn('McaAppScope.sameTarget(expectedPackage,s.pkg,expected,s.digest)',service)
        self.assertIn('McaAppScope.sameTarget(expectedPackage,check.pkg,expected,check.digest)',service)
        self.assertIn('String details=name+"\\nApp: "+s.pkg',service)
        self.assertIn('.put("package",s.pkg)',service)
        self.assertIn('FLAG_SYSTEM)==0',service)
        self.assertIn('FLAG_SECURE',service)
        self.assertIn('takeScreenshotOfWindow',service)
        self.assertIn('if(!read&&readOnly)',service)
        self.assertIn('session.equals(armedSession)',service)
    def test_unified_configuration_reuses_authoritative_keys_and_tools(self):
        import re
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        model=(root/"McaConfiguration.java").read_text()
        ui=(root/"McaDashboardActivity.java").read_text()
        prefs=(root/"McaSettings.java").read_text()
        java_test=(Path(__file__).resolve().parent/"McaConfigurationTest.java").read_text()
        units=set(re.findall(r'add\("([A-Za-z_]+)"',model))
        for k in re.findall(r'"([a-z_]+)"',re.search(r'BOOL=\{(.*?)\};',prefs).group(1)):
            self.assertIn(k,units)
        for k in re.findall(r'INTS.put\("([a-z_]+)"',prefs):
            self.assertIn(k,units)
        for decl,source,fixture in (("TOOLS",prefs,"MOBILE"),("TOOLS",(root/"McaAndroidService.java").read_text(),"ANDROID")):
            self.assertEqual(re.search(decl+r'=\{(.*?)\};',source).group(1),re.search(fixture+r'=\{(.*?)\};',java_test).group(1))
        self.assertIn("new McaConfiguration(McaSettings.TOOLS,McaSettings.WRITE,McaAndroidService.TOOLS)",ui)
        self.assertIn("knowledge.chain(knowledge.goals.get(goalIndex),authFor(session))",ui)
        self.assertIn("knowledge.view(McaConfiguration.TOPICS[topicIndex])",ui)
        self.assertNotIn("SharedPreferences",model)
        self.assertNotIn("McaGatewayClient",model)
        self.assertNotIn("startCloud",model)
    def test_configuration_checks_are_nonarming_and_no_secret_storage(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        ui=(root/"McaDashboardActivity.java").read_text()
        obs=ui.split("private static final class Observation",1)[1].split("private LinearLayout body",1)[0]
        for field in ('"api_key"','"client_secret"','"device_key"','"pair"','"token"'):
            self.assertNotIn(field,obs)
        check=ui.split("private void checkReadiness()",1)[1].split("private void updateKnowledge()",1)[0]
        self.assertIn("McaConfiguration.requiredChecks(knowledgeStatus.keySet())",check)
        self.assertIn("McaProofService.running||McaProofService.cloudActive||tunnelActive()",check)
        self.assertNotIn("startCloud",check)
        self.assertNotIn("cloud_start",check)
        self.assertNotIn("key_rotate",check)
        self.assertIn("authenticated ChatGPT tools/list must be checked in the client",ui)
        self.assertIn("OBSERVATION_MS=90000L",ui)
    def test_live_configuration_observes_exact_acknowledged_lease(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        svc=(root/"McaProofService.java").read_text()
        ui=(root/"McaDashboardActivity.java").read_text()
        self.assertLess(svc.index('if(!started.optBoolean("ok"))'),svc.index("confirmedTools=Collections.unmodifiableSet(granted)"))
        self.assertLess(svc.index("confirmedTools=Collections.unmodifiableSet(granted)"),svc.index("activeCloud=this;directActive=directMode"))
        self.assertIn("s==null||!running||!cloudActive||s.stopping||remaining<=0",svc)
        self.assertIn("session.tools.contains(id)",ui)
        self.assertIn("Starting / stopping · not confirmed",ui)
    def test_status_panels_are_outside_scroll_on_all_mca_activities(self):
        root=Path(__file__).resolve().parents[1]/"overlay/app/src/main/java/com/termux/app/mca"
        for file,status in (("McaDashboardActivity.java","live=text(header"),("McaPairingActivity.java","status=label(header"),("McaActivity.java","summary=add(header"),("McaTestCredentialsActivity.java","status=add(header")):
            ui=(root/file).read_text()
            self.assertIn(status,ui)
            self.assertLess(ui.index("root.addView(header)"),ui.index("root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1))"))
            self.assertIn("setContentView(root)",ui)
            self.assertNotIn("setContentView(scroll)",ui)
        ui=(root/"McaDashboardActivity.java").read_text()
        self.assertIn('operation=text(header',ui)
        self.assertIn('case "commands":detail=queueState',ui)
        self.assertIn('case "guide":case "knowledge":detail=guideOutcome',ui)
    def test_policy_read_is_independent_but_mutations_keep_pair_check(self):
        import contextlib,io
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            cfg=self.cfg
            policy=dict(revision=0,pair_seconds=7200,access_seconds=1800,refresh_seconds=86400,code_seconds=300,probe_enabled=1)
            class Client:
                def __init__(self,*args): pass
                def request(self,method,url,token,body):
                    if url.endswith("/device/manage/status"):
                        return 200,dict(marker=g.MARKER,version=2,settings=policy,counts=dict(requests=0,codes=0,access=0,refresh=0),events={})
                    if url.endswith("/device/pair/status"):
                        return 200,dict(marker=g.MARKER,version=1,matches=False,state="available",seconds=7200)
                    raise AssertionError("unexpected request")
            # Actual private helper dispatcher; authenticated read only.
            with patch.multiple(g,LOCK=path/"lock",RECOVERY_PENDING=path/"recovery",ROTATION_PENDING=path/"rotation",PENDING=path/"pairing",REPAIR_PENDING=path/"repair",Client=Client),patch.object(g,"read_config",return_value=cfg):
                def invoke(mode):
                    out=io.StringIO()
                    with patch("sys.stdin",io.StringIO(json.dumps({"mode":mode})+"\n")),contextlib.redirect_stdout(out):g.main()
                    return json.loads(out.getvalue())
                result=invoke("policy_status")
                self.assertTrue(result["ok"]);self.assertEqual(result["settings"],policy)
                for secret in ("device_key","client_secret","pair"):self.assertNotIn(cfg[secret],json.dumps(result))
                self.assertEqual(invoke("inspect")["error"],"PAIR_HASH_MISMATCH")
                self.assertEqual(invoke("settings")["error"],"PAIR_HASH_MISMATCH")
                self.assertEqual(invoke("revoke")["error"],"PAIR_HASH_MISMATCH")
    def test_empty_allowlist(self):
        r=remote_mcp.Remote("https://proof.example","https://chatgpt.com/callback",allowed_tools=set())
        self.assertEqual(r.tools,[])
if __name__=="__main__":unittest.main()
