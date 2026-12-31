import errno,json,os,pathlib,shutil,subprocess,sys,tempfile,time,unittest
from types import SimpleNamespace
from unittest import mock
ROOT=pathlib.Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"
sys.path.insert(0,str(ROOT))
TMP=tempfile.TemporaryDirectory()
os.environ["MCA_STATE_DIR"]=TMP.name+"/state"
import mca_full as full
import mca as core

def tool(name,args={}):
    result=full.call(name,args)
    return json.loads(result["content"][0]["text"])
class TestFull(unittest.TestCase):
    def setUp(self):
        full.init();core.disarm()
    def arm(self):core.arm(2)
    def request(self,argv=None,seconds=5):
        data=tool("termux_request_command",{"argv":argv or [sys.executable,"-c","print('approved test')"],"reason":"verify exact command","timeout_seconds":seconds})
        self.assertTrue(data["ok"],data)
        return data["data"]["request_id"]
    def test_capability_count_and_disarmed_rejection(self):
        self.assertEqual(len(full.TOOLS),21)
        self.assertTrue(tool("mobile_ping",{"nonce":"test"})["ok"])
        self.assertTrue(tool("termux_capabilities")["ok"])
        self.assertFalse(tool("termux_system_info")["ok"])
        self.assertFalse(tool("termux_request_command",{"argv":["true"],"reason":"test","timeout_seconds":1})["ok"])
    def test_scoped_files_and_create_only(self):
        self.arm();self.assertTrue(tool("termux_make_directory",{"path":"sub"})["ok"])
        self.assertTrue(tool("termux_create_text",{"path":"sub/test.txt","text":"hello"})["ok"])
        self.assertFalse(tool("termux_create_text",{"path":"sub/test.txt","text":"overwrite"})["ok"])
        r=tool("termux_read_text",{"path":"sub/test.txt"})["data"]
        self.assertEqual(r["text"],"hello")
        self.assertEqual(r["sha256"],tool("termux_hash_file",{"path":"sub/test.txt"})["data"]["sha256"])
        self.assertEqual(tool("termux_list_files",{"path":"sub"})["data"]["entries"][0]["name"],"test.txt")
    def test_path_escape_and_symlink(self):
        self.arm()
        outside=pathlib.Path(TMP.name)/"secret";outside.write_text("private")
        (full.PROJECTS/"symlink").symlink_to(outside)
        (full.PROJECTS/"directorylink").symlink_to(outside.parent,target_is_directory=True)
        for path in ("../secret",str(outside),"symlink","directorylink/secret",".hidden","//secret"):
            self.assertFalse(tool("termux_read_text",{"path":path})["ok"],path)
        self.assertFalse(tool("termux_create_text",{"path":"directorylink/new","text":"x"})["ok"])
        self.assertFalse((outside.parent/"new").exists())
    def test_real_hardlink_when_supported(self):
        self.arm()
        outside=pathlib.Path(TMP.name)/"hardlink-source";outside.write_text("private")
        target=full.PROJECTS/"hardlink"
        link=getattr(os,"link",None)
        if callable(link):
            try:link(outside,target)
            except OSError as exc:
                if exc.errno not in (errno.EACCES,errno.EPERM,errno.ENOSYS,errno.EOPNOTSUPP,errno.EXDEV):
                    raise
                self.skipTest("Platform/filesystem disallows hard-link fixture: "+str(exc.errno))
        else:
            # Android builds may omit os.link. Try the ordinary platform utility,
            # without altering permissions or bypassing any OS restriction.
            exe=shutil.which("ln")
            if exe is None:self.skipTest("No os.link or ln utility for real hard-link fixture")
            result=subprocess.run([exe,str(outside),str(target)],capture_output=True,timeout=5)
            if result.returncode!=0:
                self.skipTest("os.link absent and ln cannot create a real hard-link fixture")
        source_stat=outside.stat();target_stat=target.stat()
        self.assertGreater(source_stat.st_nlink,1)
        self.assertEqual((source_stat.st_dev,source_stat.st_ino),(target_stat.st_dev,target_stat.st_ino))
        self.assertFalse(tool("termux_read_text",{"path":"hardlink"})["ok"])
        self.assertFalse(tool("termux_hash_file",{"path":"hardlink"})["ok"])
        names=[entry["name"] for entry in tool("termux_list_files",{"path":"."})["data"]["entries"]]
        self.assertNotIn("hardlink",names)
    def test_hardlink_guard_with_simulated_link_count(self):
        # Independently check the runtime rejection branch even when the OS
        # prevents creation of a real hard link. The fixture is ordinary.
        self.arm()
        self.assertTrue(tool("termux_create_text",{"path":"link-check.txt","text":"fixture"})["ok"])
        actual_fstat=os.fstat
        def multiply_link_count(fd):
            st=actual_fstat(fd)
            return SimpleNamespace(st_mode=st.st_mode,st_nlink=2)
        with mock.patch("mca_full.os.fstat",side_effect=multiply_link_count):
            with self.assertRaisesRegex(full.ToolError,"single-link"):
                with full.regular_file("link-check.txt"):self.fail("Multi-link file was opened")
            self.assertFalse(tool("termux_read_text",{"path":"link-check.txt"})["ok"])
            self.assertFalse(tool("termux_hash_file",{"path":"link-check.txt"})["ok"])
    def test_validation_and_bounds(self):
        self.arm()
        for args in ({"argv":["echo"],"reason":"test","timeout_seconds":True},{"argv":["echo"],"reason":"test","timeout_seconds":61},{"argv":["echo","x\n"],"reason":"test","timeout_seconds":1},{"argv":["echo"],"reason":"test","timeout_seconds":1,"shell":True}):
            self.assertFalse(tool("termux_request_command",args)["ok"])
        self.assertFalse(tool("termux_vibrate",{"milliseconds":1001})["ok"])
        self.assertFalse(tool("termux_create_text",{"path":"oversize","text":"é"*20000})["ok"])
    def test_queue_does_not_execute_and_reject(self):
        self.arm();marker=full.PROJECTS/"never-created"
        req=self.request([sys.executable,"-c",f"open({str(marker)!r},'w').write('bad')"])
        self.assertFalse(marker.exists())
        self.assertEqual(tool("termux_command_result",{"request_id":req})["data"]["state"],"pending")
        self.assertEqual(full.local_reject(req)["state"],"rejected")
        self.assertFalse(marker.exists())
        self.assertTrue(tool("termux_command_result",{"request_id":req})["ok"])
    def test_no_remote_approval_and_no_noninteractive_cli(self):
        self.arm();req=self.request()
        self.assertFalse(tool("termux_approve_command",{"request_id":req})["ok"])
        with mock.patch("sys.stdin.isatty",return_value=False),self.assertRaises(full.ToolError):
            full.local_approve(req)
    def test_local_confirmation_and_one_shot(self):
        self.arm();req=self.request()
        with mock.patch("sys.stdin.isatty",return_value=True),mock.patch("sys.stdout.isatty",return_value=True),mock.patch("builtins.input",return_value="NO"):
            full.local_approve(req)
        self.assertEqual(tool("termux_command_result",{"request_id":req})["data"]["state"],"pending")
        with mock.patch("sys.stdin.isatty",return_value=True),mock.patch("sys.stdout.isatty",return_value=True),mock.patch("builtins.input",return_value="APPROVE "+req):
            full.local_approve(req)
            with self.assertRaises(full.ToolError):full.local_approve(req)
        res=tool("termux_command_result",{"request_id":req})["data"]
        self.assertTrue(res["result"]["completed"]);self.assertEqual(res["result"]["stdout"],"approved test\n")
    def test_lease_change_and_rearm(self):
        self.arm();req=self.request();core.disarm();self.arm()
        self.assertFalse(tool("termux_command_result",{"request_id":req})["ok"])
        with full.queue_lock():self.assertEqual(full.expire_record(full.load_record(req))["state"],"expired")
    def test_output_bound(self):
        self.arm()
        r=full.bounded([sys.executable,"-c","print('x'*100000)"],time.monotonic()+5,full.lease_id())
        self.assertEqual(r["stopped_reason"],"output limit")
        self.assertFalse(r["completed"]);self.assertLessEqual(len(r["stdout"].encode()),full.MAX_OUTPUT)
    def test_timeout(self):
        self.arm()
        r=full.bounded([sys.executable,"-c","import time;time.sleep(20)"],time.monotonic()+0.25,full.lease_id())
        self.assertEqual(r["stopped_reason"],"time limit")
        self.assertFalse(r["completed"])
    def test_disarm_during_command(self):
        import threading
        self.arm();lease=full.lease_id()
        t=threading.Timer(0.25,core.disarm);t.start()
        try:r=full.bounded([sys.executable,"-c","import time;time.sleep(20)"],time.monotonic()+5,lease)
        finally:t.join()
        self.assertEqual(r["stopped_reason"],"lease ended")
    def test_android_call_fail_closed_on_host(self):
        self.arm()
        with mock.patch("mca.is_termux",return_value=False):
            self.assertFalse(tool("termux_toast",{"text":"hello"})["ok"])
    def test_android_argv_and_bounds_mock(self):
        self.arm()
        with mock.patch("mca.is_termux",return_value=True),mock.patch("mca_full.fixed",return_value={"completed":True,"exit_code":0,"stopped_reason":None}) as f:
            self.assertFalse(tool("termux_toast",{"text":"--help"})["ok"]);f.assert_not_called()
            data=tool("termux_notify",{"text":"verify"})["data"]
            self.assertFalse(data["physical_effect_verified"])
            f.assert_called_once_with(["termux-notification","--title","Mobile Control Adapter","--content","verify"])
if __name__=="__main__":
    try:unittest.main(verbosity=2)
    finally:TMP.cleanup()
