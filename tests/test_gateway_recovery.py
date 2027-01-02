import copy, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"))
import gateway_pair as g
BASE="https://termux-mca-gateway-0123456789abcdef.owner.workers.dev"
ACCOUNT="a"*32
DBID="11111111-2222-3333-4444-555555555555"
NAME=BASE.split("://")[1].split(".")[0]
class Gateway:
    token="t"*40
    def __init__(self):
        self.rows=dict(marker=g.MARKER,pair_hash=g.digest("c"*64),revision=7,generation=4,
                       pair_seconds=7200,access_seconds=1800,refresh_seconds=86400,code_seconds=300,probe_enabled=1,
                       key_revision=9,key_hash=g.digest("mca_"+"a"*64),key_expires=9999999999,
                       **{k:1 for k in g.RECOVERY_ROWS})
        self.original=copy.deepcopy(self.rows)
        self.binding=DBID;self.sub="owner";self.base=BASE;self.stage="old";self.writes=[];self.lost=None
    def api(self,method,path,data=None,content_type=None):
        assert path.startswith("/accounts/"+ACCOUNT+"/"),path
        if method=="GET":
            if path.endswith("/workers/subdomain"):return {"subdomain":self.sub}
            if "/d1/database?name=" in path:return [{"name":NAME,"uuid":DBID}]
            if path.endswith("/settings"):
                return {"bindings":[{"name":"BASE","type":"plain_text","text":self.base},{"name":"DB","type":"d1","id":self.binding},
                       {"name":"CLIENT_SECRET","type":"secret_text"},{"name":"DEVICE_KEY","type":"secret_text"}]}
        if method=="POST": 
            assert path.endswith("/"+DBID+"/query") and data=={"sql":g.RECOVERY_SNAPSHOT_SQL}
            return [{"success":True,"results":[copy.deepcopy(self.rows)]}]
        if method=="PUT":
            assert path.endswith("/workers/scripts/"+NAME) and self.stage in ("old","maintenance")
            assert g.RECOVERY_PENDING.is_file()
            self.stage="maintenance" if b"gateway_recovery_maintenance" in data else "final"
            self.writes.append(self.stage)
            if self.lost==self.stage:self.lost=None;raise g.Failure("NETWORK")
            return {}
        assert False,(method,path)
    def request(self,method,url,token=None,data=None,content_type=None):
        assert url.startswith(BASE+"/")
        path=url[len(BASE):]
        if path=="/health":return 200,{"ok":True,"marker":g.MARKER}
        stage=g.at(g.RECOVERY_PENDING)
        if path.startswith("/device/recovery/"):
            if self.stage=="old":return 401,{}
            assert token==stage["device_key"]
            if self.stage=="final":return 404,{}
            if path.endswith("/reset"):
                assert self.rows["pair_hash"]==data["previous"]
                self.rows["pair_hash"]=data["next"];self.rows["revision"]+=1;self.rows["generation"]+=1
                for k in g.RECOVERY_ROWS:self.rows[k]=0
                self.writes.append("reset")
                if self.lost=="reset":self.lost=None;raise g.Failure("NETWORK")
            return 200,dict(version=1,marker=g.MARKER,state="reset" if self.rows["pair_hash"]==data["next"] else "locked")
        assert self.stage=="final"
        if path=="/device/poll":return 400,{"error":"invalid_request"}
        if path=="/token":return 400,{"error":"unsupported_grant_type"}
        if path=="/device/pair/status":return 200,dict(version=1,marker=g.MARKER,matches=data["hash"]==self.rows["pair_hash"],state="available",seconds=7200)
        if path=="/device/manage/status":return 200,dict(version=2,marker=g.MARKER,settings={k:self.rows[k] for k in (*g.LIMITS,"revision")},counts=dict(requests=0,codes=0,access=0,refresh=0),events={})
        if path=="/device/keys/status":return 200,dict(version=1,marker=g.MARKER,revision=self.rows["key_revision"],active=True,seconds=7200)
        if path=="/device/tools/status":return 200,dict(version=3,marker=g.MARKER,active=False,mode="",seconds=0)
        assert False,path
class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.patch=patch.multiple(g,CONFIG=p/"cfg",RECOVERY_PENDING=p/"recovery",PENDING=p/"pair",REPAIR_PENDING=p/"repair",ROTATION_PENDING=p/"rotate")
        self.patch.start();self.g=Gateway()
    def tearDown(self):self.patch.stop();self.tmp.cleanup()
    def run_recover(self,base=BASE,confirm="RECOVER"):
        return g.recover_gateway(self.g,self.g,ACCOUNT,base,confirm)
    def check_success(self,r):
        self.assertTrue(r["ok"] and r["recovered"] and r["api_key_active"])
        self.assertEqual(self.g.writes,["maintenance","reset","final"])
        self.assertEqual(self.g.rows["key_hash"],self.g.original["key_hash"])
        self.assertEqual(self.g.rows["key_revision"],self.g.original["key_revision"])
        self.assertEqual(self.g.rows["key_expires"],self.g.original["key_expires"])
        self.assertFalse(any(self.g.rows[k] for k in g.RECOVERY_ROWS))
        cfg=g.read_config();self.assertEqual(g.digest(cfg["pair"]),self.g.rows["pair_hash"])
        self.assertFalse(g.RECOVERY_PENDING.exists())
        self.assertEqual(g.CONFIG.stat().st_mode&0o777,0o600)
        for k in ("pair","client_secret","device_key"):self.assertNotIn(cfg[k],str(r))
        self.assertNotIn(self.g.token,str(cfg))
    def test_full_recovery(self):self.check_success(self.run_recover())
    def test_wrong_binding_stops_before_mutation(self):
        self.g.binding="wrong"
        with self.assertRaisesRegex(g.Failure,"BINDINGS_MISMATCH"):self.run_recover()
        self.assertEqual(self.g.writes,[]);self.assertFalse(g.RECOVERY_PENDING.exists())
    def test_account_mismatch(self):
        self.g.sub="other"
        with self.assertRaisesRegex(g.Failure,"SUBDOMAIN_MISMATCH"):self.run_recover()
        self.assertEqual(self.g.writes,[])
    def test_missing_confirmation(self):
        with self.assertRaisesRegex(g.Failure,"CONFIRMATION_REQUIRED"):self.run_recover(confirm="")
        self.assertEqual(self.g.writes,[])
    def test_existing_config_never_replaced(self):
        g.save_config(dict(base=BASE,client_secret="a"*64,device_key="b"*64,pair="c"*64))
        with self.assertRaisesRegex(g.Failure,"EXISTING_LOCAL_PROFILE"):self.run_recover()
        self.assertEqual(self.g.writes,[])
    def test_unverified_marker(self):
        self.g.rows["marker"]="different"
        with self.assertRaisesRegex(g.Failure,"DB_PROOF_MISMATCH"):self.run_recover()
        self.assertEqual(self.g.writes,[])
    def test_lost_maintenance_response(self):
        self.g.lost="maintenance"
        with self.assertRaisesRegex(g.Failure,"NETWORK"):self.run_recover()
        old=g.at(g.RECOVERY_PENDING)
        self.check_success(self.run_recover())
        self.assertEqual(g.read_config(),old)
    def test_lost_reset_response(self):
        self.g.lost="reset"
        with self.assertRaisesRegex(g.Failure,"NETWORK"):self.run_recover()
        self.check_success(self.run_recover())
    def test_lost_final_response(self):
        self.g.lost="final"
        with self.assertRaisesRegex(g.Failure,"NETWORK"):self.run_recover()
        self.check_success(self.run_recover())
    def test_changed_api_key_stops_at_maintenance(self):
        self.g.lost="maintenance"
        with self.assertRaisesRegex(g.Failure,"NETWORK"):self.run_recover()
        self.g.rows["key_revision"]+=1
        with self.assertRaisesRegex(g.Failure,"KEY_OR_POLICY_CHANGED"):self.run_recover()
        self.assertEqual(self.g.writes,["maintenance"])
        self.assertTrue(g.RECOVERY_PENDING.is_file());self.assertFalse(g.CONFIG.exists())
if __name__=="__main__":unittest.main()
