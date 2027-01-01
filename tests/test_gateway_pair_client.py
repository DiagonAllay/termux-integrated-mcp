import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"))
import gateway_pair as m

class Mock:
    def __init__(self,cfg,state):
        self.hash=m.digest(cfg["pair"]);self.state=state;self.drop=False;self.writes=0
    def request(self,method,url,token,body):
        assert token=="b"*64
        if url.endswith("/renew"):
            self.writes+=1
            if body["previous"]!=self.hash or (body["mode"]=="auto" and self.state!="expired"):
                return 409,{"error":"conflict"}
            self.hash=body["next"];self.state="available"
            if self.drop: self.drop=False;raise m.Failure("NETWORK")
            candidate=body["next"]
        else: candidate=body["hash"]
        return 200,dict(marker=m.MARKER,version=1,matches=self.hash==candidate,state=self.state,seconds=7200 if self.state=="available" else 0)
class Test(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        m.CONFIG=Path(self.temp.name)/"config"
        m.PENDING=m.CONFIG.with_name("pending")
        m.REPAIR_PENDING=m.CONFIG.with_name("repair")
        self.cfg=dict(base="https://termux-mca-gateway-0123456789abcdef.owner.workers.dev",client_secret="a"*64,device_key="b"*64,pair="c"*64)
        m.save_config(self.cfg)
    def tearDown(self):self.temp.cleanup()
    def test_auto_used_locked_and_current_unchanged(self):
        for state in ("used","locked","available"):
            client=Mock(self.cfg,state)
            self.assertEqual(m.check(client,self.cfg,"auto")[0],self.cfg)
            self.assertEqual(client.writes,0)
    def test_expired_and_persisted(self):
        client=Mock(self.cfg,"expired")
        cfg,s=m.check(client,self.cfg,"auto")
        self.assertNotEqual(cfg["pair"],self.cfg["pair"])
        self.assertEqual(m.read_config(),cfg)
        self.assertEqual(s["state"],"available")
        self.assertEqual(cfg["device_key"],self.cfg["device_key"])
        self.assertEqual(cfg["client_secret"],self.cfg["client_secret"])
    def test_ambiguous_commit_recovers_without_second_write(self):
        client=Mock(self.cfg,"expired");client.drop=True
        with self.assertRaises(m.Failure):m.check(client,self.cfg,"auto")
        self.assertTrue(m.PENDING.exists())
        cfg,s=m.check(client,self.cfg,"manual")
        self.assertEqual(m.digest(cfg["pair"]),client.hash)
        self.assertEqual(client.writes,1)
        self.assertFalse(m.PENDING.exists())
    def test_mismatch_does_not_write(self):
        client=Mock(self.cfg,"expired");client.hash="0"*64
        with self.assertRaisesRegex(m.Failure,"PAIR_HASH_MISMATCH"):m.check(client,self.cfg,"auto")
        self.assertEqual(client.writes,0)
    def test_manual_consumed(self):
        client=Mock(self.cfg,"used")
        cfg,s=m.check(client,self.cfg,"manual")
        self.assertNotEqual(cfg["pair"],self.cfg["pair"])
        self.assertEqual(client.writes,1)
if __name__=="__main__":unittest.main()
