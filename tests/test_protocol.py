"""Portable stdlib MCP protocol and authorization regression tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SERVER = Path(__file__).resolve().parents[1] / "overlay/app/src/main/assets/mca/mca.py"

class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name) / "state"
        self.env = dict(os.environ, MCA_STATE_DIR=str(self.state))
        self.proc = subprocess.Popen([sys.executable,str(SERVER),"serve"],env=self.env,
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                     text=True,bufsize=1)
        self.ident=0
        init = self.rpc("initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"test","version":"1"}})
        self.assertEqual(init["result"]["serverInfo"]["name"],"mobile-control-adapter")
        self.send({"jsonrpc":"2.0","method":"notifications/initialized"})
    def tearDown(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()
        self.proc.stderr.close()
        self.temp.cleanup()
    def send(self,msg):
        self.proc.stdin.write(json.dumps(msg)+"\n")
        self.proc.stdin.flush()
    def rpc(self,method,params=None):
        self.ident+=1
        self.send({"jsonrpc":"2.0","id":self.ident,"method":method,"params":params or {}})
        result=json.loads(self.proc.stdout.readline())
        self.assertEqual(self.ident,result["id"])
        return result
    def tool(self,name,args=None,ok=True):
        result=self.rpc("tools/call",{"name":name,"arguments":args or {}})["result"]
        body=json.loads(result["content"][0]["text"])
        self.assertEqual(result["isError"],not ok)
        self.assertEqual(body["ok"],ok)
        return body.get("data") if ok else body["error"]
    def local(self,*args):
        return json.loads(subprocess.check_output([sys.executable,str(SERVER),*args],env=self.env))
    def test_discovery_and_ping(self):
        tools=self.rpc("tools/list")["result"]["tools"]
        self.assertEqual(len(tools),7)
        self.assertEqual(self.tool("mobile_ping",{"nonce":"phone-probe"})["nonce"],"phone-probe")
        self.assertFalse(self.tool("mobile_status")["armed"])
    def test_disarmed_and_armed_diagnostic(self):
        self.tool("mobile_run_diagnostic",{"task":"python_version"},False)
        self.local("arm","--minutes","1")
        self.assertTrue(self.tool("mobile_status")["armed"])
        result=self.tool("mobile_run_diagnostic",{"task":"python_version"})
        self.assertEqual(result["exit_code"],0)
        self.assertIn("Python",result["stdout"])
        self.local("disarm")
        self.tool("mobile_run_diagnostic",{"task":"python_version"},False)
    def test_notes(self):
        self.local("arm")
        self.assertEqual(self.tool("mobile_list_notes")["notes"],[])
        self.assertTrue(self.tool("mobile_create_note",{"filename":"proof.txt","text":"مرحبا Mobile V1"})["created"])
        self.assertEqual(self.tool("mobile_read_note",{"filename":"proof.txt"})["text"],"مرحبا Mobile V1")
        self.assertEqual(len(self.tool("mobile_list_notes")["notes"]),1)
        self.tool("mobile_create_note",{"filename":"proof.txt","text":"replace"},False)
        self.assertEqual(self.tool("mobile_read_note",{"filename":"proof.txt"})["text"],"مرحبا Mobile V1")
    def test_reject_escape_and_symlink(self):
        self.local("arm")
        self.tool("mobile_create_note",{"filename":"../outside.txt","text":"x"},False)
        outside=Path(self.temp.name)/"secret.txt"
        outside.write_text("secret")
        (self.state/"workspace"/"link.txt").symlink_to(outside)
        self.tool("mobile_read_note",{"filename":"link.txt"},False)
        self.tool("mobile_create_note",{"filename":"link.txt","text":"attack"},False)
        self.assertEqual(outside.read_text(),"secret")
        self.assertEqual(self.tool("mobile_list_notes")["notes"],[])
    def test_reject_shell_and_extra_arguments(self):
        self.local("arm")
        self.tool("mobile_run_diagnostic",{"task":"python_version; rm -rf /"},False)
        self.tool("mobile_run_diagnostic",{"task":"python_version","command":"sh"},False)
        self.tool("shell",{"command":"echo secret"},False)
    def test_limits_and_audit(self):
        self.local("arm")
        self.tool("mobile_create_note",{"filename":"too_big.txt","text":"é"*10000},False)
        self.tool("mobile_create_note",{"filename":"audit.txt","text":"private payload"},True)
        log=(self.state/"audit.jsonl").read_text()
        self.assertNotIn("private payload",log)
        self.assertNotIn("audit.txt",log)
        self.assertIn("mobile_create_note",log)
    def test_expired_lease(self):
        self.local("arm")
        (self.state/"lease.json").write_text('{"expires_at":1}')
        self.assertFalse(self.tool("mobile_status")["armed"])
        self.tool("mobile_list_notes",{},False)

if __name__=="__main__":
    unittest.main(verbosity=2)
