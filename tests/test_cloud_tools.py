import json, os, sys, tempfile, unittest, time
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
