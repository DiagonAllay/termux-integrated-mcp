import json, os, sys, tempfile, unittest, time, pty, select, subprocess
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
assets=root/"overlay/app/src/main/assets/mca"
sys.path.insert(0,str(assets))
state=tempfile.TemporaryDirectory()
os.environ["MCA_STATE_DIR"]=str(Path(state.name)/"state")
import cloud_tools as c
import gateway_pair as g
class TestCloudTools(unittest.TestCase):
    def setUp(self):
        c.core.disarm()
        self.session="1"*64
        self.cfg=dict(base="https://termux-mca-gateway-0123456789abcdef.owner.workers.dev",client_secret="a"*64,device_key="b"*64,pair="c"*64)
    def tearDown(self):c.core.disarm()
    def arm(self,tools=None):c.local_arm(self.session,60,tools or sorted(c.NAMES))
    def job(self,name,args):
        return dict(id="2"*64,name=name,args=args,claim="3"*64,session=self.session,expires=int(time.time())+20)
    def dispatch(self,name,args):
        return json.loads(c.dispatch(self.job(name,args),self.session)["content"][0]["text"])
    def test_catalog_matches_engine(self):
        js=(assets/"gateway_pair_worker.mjs").read_text()
        catalog=json.loads(js.split("const EXTENDED=",1)[1].split(";\n",1)[0])
        self.assertEqual(catalog,[x for x in c.full.TOOLS if x["name"]!="mobile_ping"])
        self.assertEqual(len(catalog),20)
    def test_disarm_and_different_lease(self):
        with self.assertRaises(c.core.ToolError):self.dispatch("termux_capabilities",{})
        self.arm(["termux_capabilities"])
        with self.assertRaises(c.core.ToolError):self.dispatch("termux_create_text",{"path":"denied.txt","text":"no"})
        with self.assertRaises(c.core.ToolError):c.dispatch(self.job("termux_capabilities",{}),"f"*64)
        self.assertTrue(self.dispatch("termux_capabilities",{})["ok"])
        c.local_stop("f"*64);self.assertTrue(c.core.lease_info()["armed"])
        c.local_stop(self.session);self.assertFalse(c.core.lease_info()["armed"])
    def test_scoped_file_operations(self):
        self.arm()
        self.assertTrue(self.dispatch("termux_make_directory",{"path":"project"})["ok"])
        self.assertTrue(self.dispatch("termux_create_text",{"path":"project/demo.txt","text":"known content"})["ok"])
        r=self.dispatch("termux_read_text",{"path":"project/demo.txt"})
        self.assertEqual(r["data"]["text"],"known content")
        self.assertFalse(self.dispatch("termux_create_text",{"path":"project/demo.txt","text":"overwrite"})["ok"])
        self.assertFalse(self.dispatch("termux_read_text",{"path":"../secret"})["ok"])
        self.assertTrue(self.dispatch("termux_hash_file",{"path":"project/demo.txt"})["ok"])
        self.assertTrue(self.dispatch("mobile_create_note",{"filename":"cloud.txt","text":"hello"})["ok"])
        self.assertEqual(self.dispatch("mobile_read_note",{"filename":"cloud.txt"})["data"]["text"],"hello")
    def test_command_is_only_queued(self):
        self.arm(["termux_request_command","termux_command_result"])
        with patch.object(c.full.subprocess,"Popen",side_effect=AssertionError("remote execution forbidden")):
            r=self.dispatch("termux_request_command",{"argv":["echo","test"],"reason":"test request","timeout_seconds":3})
            self.assertFalse(r["data"]["executed"]);self.assertEqual(r["data"]["state"],"pending")
            ident=r["data"]["request_id"]
            self.assertEqual(self.dispatch("termux_command_result",{"request_id":ident})["data"]["state"],"pending")
        # Separate cloud queue and exact lease; an approved request cannot survive disarm.
        self.assertTrue((c.full.QUEUE/(ident+".json")).exists())
        c.local_stop(self.session)
        with self.assertRaises(c.core.ToolError):self.dispatch("termux_command_result",{"request_id":ident})
    def local_summary(self):
        # Real isolated helper process, with the same state as the relay.
        proc=subprocess.run([sys.executable,"-I",str(assets/"gateway_pair.py")],
            input=json.dumps({"mode":"local_commands","timeout":5})+"\n",
            capture_output=True,text=True,timeout=5)
        self.assertEqual(proc.returncode,0,proc.stderr)
        return json.loads(proc.stdout)
    def terminal(self,action,req,confirmation=None):
        # Real interactive pseudoterminal; no mocking the approval boundary.
        master,slave=pty.openpty()
        proc=subprocess.Popen([sys.executable,"-I",str(assets/"cloud_tools.py"),action,req],
            stdin=slave,stdout=slave,stderr=slave)
        os.close(slave)
        output=b""
        sent=False
        try:
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try:chunk=os.read(master,8192)
                    except OSError:break
                    if not chunk:break
                    output+=chunk
                    if confirmation is not None and not sent and b"to run once:" in output:
                        os.write(master,(confirmation+"\n").encode());sent=True
                elif proc.poll() is not None:break
            self.assertIsNotNone(proc.poll() if proc.poll() is not None else proc.wait(timeout=3))
            self.assertEqual(proc.returncode,0,output.decode(errors="replace"))
            if confirmation is not None:self.assertTrue(sent)
            return output.decode(errors="replace")
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            os.close(master)
    def test_live_queue_summary_and_cross_process_approval(self):
        # Submission creates a private persisted record; old dashboard had no reader.
        self.arm(["termux_request_command","termux_command_result"])
        marker=c.full.PROJECTS/"queue-approved.txt"
        marker.unlink(missing_ok=True)
        req=self.dispatch("termux_request_command",{"argv":[sys.executable,"-c",
          "from pathlib import Path; Path('queue-approved.txt').write_text('approval proof'); print('approval proof')"],
          "reason":"private reason must not be in summary","timeout_seconds":5})["data"]["request_id"]
        self.assertFalse(marker.exists())
        summary=self.local_summary()
        self.assertTrue(summary["ok"])
        item=next(r for r in summary["pending"] if r["id"]==req)
        self.assertEqual(set(item),{"id","state","seconds_remaining"})
        self.assertGreater(item["seconds_remaining"],0)
        self.assertNotIn("private reason",json.dumps(summary))
        self.assertNotIn(self.session,json.dumps(summary))
        self.assertIn("private reason",self.terminal("approve",req,"NO"))
        self.assertFalse(marker.exists())
        self.assertIn("approval proof",self.terminal("approve",req,"APPROVE "+req))
        self.assertEqual(marker.read_text(),"approval proof")
        result=self.dispatch("termux_command_result",{"request_id":req})["data"]
        self.assertEqual(result["state"],"finished")
        self.assertEqual(result["result"]["stdout"],"approval proof\n")
        summary=self.local_summary()
        self.assertNotIn(req,[r["id"] for r in summary["pending"]])
        self.assertIn({"id":req,"state":"finished"},summary["recent"])
    def test_local_queue_rejection_expiry_and_separate_tunnel(self):
        self.arm(["termux_request_command","termux_command_result"])
        args={"argv":["echo","never run"],"reason":"test","timeout_seconds":3}
        first=self.dispatch("termux_request_command",args)["data"]["request_id"]
        second=self.dispatch("termux_request_command",args)["data"]["request_id"]
        # An unrelated tunnel queue is never included in the cloud summary.
        tunnel=c.core.STATE/"command-requests";tunnel.mkdir(exist_ok=True)
        fake="f"*32
        (tunnel/(fake+".json")).write_text(json.dumps(dict(id=fake,state="pending")))
        self.assertNotIn(fake,json.dumps(self.local_summary()))
        self.assertIn("rejected",self.terminal("reject",first))
        self.assertEqual(self.dispatch("termux_command_result",{"request_id":first})["data"]["state"],"rejected")
        c.local_stop(self.session)
        out=self.local_summary()
        self.assertEqual(out["lease_seconds"],0);self.assertEqual(out["pending"],[])
        self.assertIn({"id":second,"state":"expired"},out["recent"])
        self.arm(["termux_request_command","termux_command_result"])
        self.assertFalse(self.dispatch("termux_command_result",{"request_id":second})["ok"])
    def test_summary_does_not_require_gateway_profile_or_lock(self):
        out=self.local_summary()
        self.assertTrue(out["ok"]);self.assertEqual(out["lease_seconds"],0)
        self.assertEqual(out["pending"],[])
        with patch.object(g,"read_config",side_effect=AssertionError("must not contact gateway")):
            self.assertTrue(c.local_queue_summary()["ok"])
    def test_extension_preserves_scope_and_pending_but_not_new_arms(self):
        self.arm(["termux_request_command","termux_command_result"])
        args={"argv":["echo","still pending"],"reason":"bounded test","timeout_seconds":3}
        ident=self.dispatch("termux_request_command",args)["data"]["request_id"]
        before=c.load_lease()
        binding=c.full.lease_id()
        class Client:
            calls=0
            def request(self,method,url,token,data):
                self.calls+=1
                self.assertions=(method,url,token,data)
                return 200,{"ok":True,"session":before["session"],"seconds":300}
        client=Client()
        with self.assertRaisesRegex(g.Failure,"INVALID_CLOUD_SESSION"):
            g.cloud_extend(client,self.cfg,{"session":self.session,"confirm":"NO"})
        self.assertEqual(client.calls,0)
        for _ in range(3):
            result=g.cloud_extend(client,self.cfg,{"session":self.session,"confirm":"EXTEND"})
            self.assertTrue(result["ok"])
            self.assertGreater(result["seconds_remaining"],290)
            self.assertLessEqual(result["seconds_remaining"],300)
            self.assertEqual(c.full.lease_id(),binding)
            self.assertEqual(c.load_lease()["tools"],before["tools"])
            self.assertEqual(self.dispatch("termux_command_result",{"request_id":ident})["data"]["state"],"pending")
        self.assertIn(ident,[r["id"] for r in self.local_summary()["pending"]])
        self.assertIn("still pending",self.terminal("approve",ident,"APPROVE "+ident))
        self.assertEqual(self.dispatch("termux_command_result",{"request_id":ident})["data"]["result"]["stdout"],"still pending\n")
        c.local_stop(self.session)
        with self.assertRaises(c.core.ToolError):
            g.cloud_extend(client,self.cfg,{"session":self.session,"confirm":"EXTEND"})
        self.arm(["termux_request_command","termux_command_result"])
        self.assertNotEqual(c.full.lease_id(),binding)
        self.assertFalse(self.dispatch("termux_command_result",{"request_id":ident})["ok"])
    def test_extension_failure_does_not_renew_and_stop_cannot_resurrect(self):
        self.arm(["termux_capabilities"])
        before=c.load_lease()
        class OldWorker:
            def request(self,*a):return 400,{"error":"invalid_request"}
        with self.assertRaisesRegex(g.Failure,"CLOUD_EXTENSION_UPGRADE_REQUIRED"):
            g.cloud_extend(OldWorker(),self.cfg,{"session":self.session,"confirm":"EXTEND"})
        self.assertEqual(c.load_lease(),before)
        class StopDuringRequest:
            def request(self,*a):
                c.local_stop(before["session"])
                return 200,{"ok":True,"session":before["session"],"seconds":300}
        with self.assertRaises(c.core.ToolError):
            g.cloud_extend(StopDuringRequest(),self.cfg,{"session":self.session,"confirm":"EXTEND"})
        self.assertFalse(c.core.LEASE.exists())
        self.arm(["termux_capabilities"])
        sync=os.fsync
        def removed_during_write(fd):
            sync(fd);c.core.LEASE.unlink()
        with patch.object(c.os,"fsync",side_effect=removed_during_write),self.assertRaises(c.core.ToolError):
            c.local_extend(self.session,time.time()+200,time.monotonic()+200)
        self.assertFalse(c.core.LEASE.exists())
    def test_stale_invalid_job(self):
        self.arm()
        with self.assertRaises(c.core.ToolError):c.dispatch(dict(self.job("termux_capabilities",{}),expires=int(time.time())-1),self.session)
        with self.assertRaises(c.core.ToolError):self.dispatch("shell",{})
        with self.assertRaises(c.core.ToolError):self.dispatch("termux_capabilities",{"unexpected":True})
    def test_local_relay_ack_and_result(self):
        cfg=self.cfg;session=self.session
        job=self.job("termux_capabilities",{})
        class Client:
            def __init__(self):self.calls=[]
            def request(self,method,url,token,data):
                assert token==cfg["device_key"]
                self.calls.append((url,data))
                if url.endswith("/arm"):return 200,{"ok":True,"session":session,"seconds":60}
                if url.endswith("/poll"):return 200,{"job":job}
                if url.endswith("/result"):
                    assert data["result"]["isError"] is False
                    assert data["claim"]==job["claim"]
                    return 200,{"ok":True}
                if url.endswith("/stop"):return 200,{"ok":True}
                raise AssertionError(url)
        client=Client()
        self.assertTrue(g.cloud_start(client,cfg,dict(session=session,seconds=60,tools=["termux_capabilities"],auth="key"))["ok"])
        self.assertEqual(g.cloud_poll(client,cfg,{"session":session}),{"ok":True,"completed":True,"tool_error":False})
        self.assertTrue(g.cloud_stop(client,cfg,{"session":session})["ok"])
        self.assertFalse(c.core.lease_info()["armed"])
    def test_native_catalog_and_separate_dispatch(self):
        js=(assets/"gateway_pair_worker.mjs").read_text()
        native=json.loads(js.split("const ANDROID=",1)[1].split(";\n",1)[0])
        self.assertEqual(native,json.loads((assets/"android_tools.json").read_text()))
        self.assertEqual(c.NATIVE,{x["name"] for x in native})
        self.arm(["android_screenshot"])
        job=self.job("android_screenshot",{})
        self.assertEqual(c.validate_job(job,self.session),"android_screenshot")
        with self.assertRaises(c.core.ToolError):c.dispatch(job,self.session)
        with self.assertRaises(c.core.ToolError):c.validate_job(self.job("android_tap",{}),self.session)
    def test_native_roundtrip_and_stale_result(self):
        self.arm(["android_screenshot"])
        job=self.job("android_screenshot",{})
        out={"isError":False,"content":[{"type":"image","mimeType":"image/jpeg","data":"/9j/2Q=="}]}
        class Client:
            def request(self,method,url,token,data):
                if url.endswith("/poll"):return 200,{"job":job}
                if url.endswith("/result"):
                    assert data["claim"]==job["claim"] and data["result"]==out
                    return 200,{"ok":True}
                raise AssertionError(url)
        client=Client()
        self.assertEqual(g.cloud_poll(client,self.cfg,{"session":self.session})["native_job"],job)
        self.assertTrue(g.cloud_native_result(client,self.cfg,{"session":self.session,"job":job,"result":out})["completed"])
        with self.assertRaises(g.Failure):g.cloud_native_result(client,self.cfg,{"session":self.session,"job":job,"result":{"isError":False,"content":[{"type":"image","mimeType":"image/png","data":"abc"}]}})
        c.local_stop(self.session)
        with self.assertRaises(c.core.ToolError):g.cloud_native_result(client,self.cfg,{"session":self.session,"job":job,"result":out})
    def test_gateway_upgrade_required(self):
        class Client:
            def __init__(self,version):self.version=version
            def request(self,*a):return 200,{"version":self.version,"marker":g.MARKER,"active":False,"mode":"","seconds":0}
        for version in (1,2):
            with self.assertRaisesRegex(g.Failure,"CLOUD_TOOLS_UPGRADE_REQUIRED"):
                g.tool_management(Client(version),self.cfg)
        self.assertEqual(g.tool_management(Client(3),self.cfg)["version"],3)
    def test_failed_cloud_arm_disarms(self):
        class Client:
            def request(self,*a):return 404,{}
        with self.assertRaises(g.Failure):g.cloud_start(Client(),self.cfg,dict(session=self.session,seconds=60,tools=["termux_capabilities"],auth="key"))
        self.assertFalse(c.core.lease_info()["armed"])
if __name__=="__main__":unittest.main()
