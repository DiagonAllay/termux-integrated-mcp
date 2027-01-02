import hashlib, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"))
import gateway_pair as g

class KeyClient:
    def __init__(self): self.revision=0;self.digest=None;self.calls=[];self.tools=[{"name":"mobile_ping"}];self.verify=True
    def request(self,method,url,token=None,data=None,content_type=None):
        self.calls.append((method,url,token,data))
        if url.endswith("/mcp-key"):
            assert self.digest==g.digest(token)
            return (200,{"jsonrpc":"2.0","id":1,"result":{"tools":self.tools}}) if self.verify else (401,{"error":"unauthorized"})
        assert token=="b"*64
        if url.endswith("/rotate"):
            if data["revision"]!=self.revision:return 409,{}
            self.digest=data["hash"];self.revision+=1
        if url.endswith("/revoke"):
            self.digest=None;self.revision+=1
        return 200,{"version":1,"marker":g.MARKER,"revision":self.revision,"active":self.digest is not None,"seconds":30*86400 if self.digest else 0}

class Tests(unittest.TestCase):
    def setUp(self):self.cfg=dict(base="https://termux-mca-gateway-0123456789abcdef.owner.workers.dev",client_secret="a"*64,device_key="b"*64,pair="c"*64)
    def test_generation_hash_only_and_verified_listing(self):
        client=KeyClient();out=g.rotate_api_key(client,self.cfg,0,30);key=out["api_key"]
        self.assertRegex(key,r"^mca_[0-9a-f]{64}$")
        self.assertEqual(client.calls[0][3],{"revision":0,"days":30,"hash":hashlib.sha256(key.encode()).hexdigest()})
        self.assertNotIn(key,json.dumps(client.calls[0]))
        self.assertEqual(client.calls[1][2],key);self.assertEqual(client.calls[1][3]["method"],"tools/list")
        self.assertNotIn(key,json.dumps(g.key_management(client,self.cfg)))
        self.assertNotIn(key,json.dumps(g.local_info(self.cfg)))
        self.assertNotIn("api_key",self.cfg)
    def test_stable_catalog_verification(self):
        names=["mobile_ping",*sorted(g.cloud_engine().NAMES)]
        self.assertEqual(len(names),30)
        c=KeyClient();c.tools=[{"name":name} for name in names]
        self.assertTrue(g.rotate_api_key(c,self.cfg,0,30)["active"])
        for invalid in (names[:-1],names+["mobile_ping"],names[:-1]+["shell"],names[:-1]+[{}]):
            c=KeyClient();c.tools=[{"name":name} for name in invalid]
            with self.assertRaisesRegex(g.Failure,"KEY_VERIFICATION_UNCONFIRMED_ROTATE_AGAIN"):
                g.rotate_api_key(c,self.cfg,0,30)
    def test_validation(self):
        cl=KeyClient()
        for rev,days in ((False,30),(-1,30),(0,31),(0,True)):
            with self.assertRaisesRegex(g.Failure,"INVALID_KEY_SETTINGS"):g.rotate_api_key(cl,self.cfg,rev,days)
        self.assertEqual(cl.calls,[])
        with self.assertRaisesRegex(g.Failure,"STALE_KEY_SETTINGS"):g.rotate_api_key(cl,self.cfg,2,30)
    def test_no_secret_if_verification_fails(self):
        for tools,verify in (([{"name":"shell"}],True),([],False)):
            c=KeyClient();c.tools=tools;c.verify=verify
            with self.assertRaisesRegex(g.Failure,"KEY_VERIFICATION_UNCONFIRMED_ROTATE_AGAIN"):g.rotate_api_key(c,self.cfg,0,30)
            self.assertTrue(g.key_management(c,self.cfg)["active"])
    def test_older_gateway_is_detected(self):
        with patch.object(KeyClient,"request",return_value=(404,{})):
            with self.assertRaisesRegex(g.Failure,"API_KEY_UPGRADE_REQUIRED"):g.key_management(KeyClient(),self.cfg)
    def test_reject_malformed_response_or_secret_echo(self):
        for d in ({"version":1,"marker":g.MARKER,"revision":0,"active":True,"seconds":0}, {"version":1,"marker":g.MARKER,"revision":0,"active":False,"seconds":0,"api_key":"not allowed"}):
            with patch.object(KeyClient,"request",return_value=(200,d)):
                with self.assertRaises(g.Failure):g.key_management(KeyClient(),self.cfg)
    def test_revoke_and_status_do_not_return_hash(self):
        c=KeyClient();g.rotate_api_key(c,self.cfg,0,30)
        result=g.key_management(c,self.cfg,"revoke",{"revision":1,"confirm":"REVOKE"});self.assertEqual(result,{"revision":2,"active":False,"seconds":0})
    def test_upgrade_only_additive_on_existing_worker_and_database(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            config=Path(d)/"profile.json"
            class Admin:
                token="t"*32
                upgraded=False
                calls=[]
                def api(self,method,path,data=None,content_type=None):
                    self.calls.append((method,path,data if isinstance(data,dict) else None))
                    if path.endswith("/workers/subdomain"): return {"subdomain":"owner"}
                    if "/d1/database?name=" in path:return [{"name":"termux-mca-gateway-0123456789abcdef","uuid":"0"*36}]
                    if method=="POST" and path.endswith("/query"):
                        if data["sql"].startswith("SELECT marker"):
                            return [{"success":True,"results":[{"marker":g.MARKER,"hash":g.digest(self_config["pair"])}]}]
                        return [{"success":True}]
                    if method=="PUT" and path.endswith("/workers/scripts/termux-mca-gateway-0123456789abcdef"):
                        self.upgraded=True
                        assert b'"name": "DB", "database_id": "000000000000000000000000000000000000"' in data
                        return {}
                    raise AssertionError((method,path))
            self_config=self.cfg;admin=Admin()
            class Public:
                def request(self,method,url,token=None,data=None):return 401,{}
            def key_state(*args,**kwargs):
                if not admin.upgraded:raise g.Failure("API_KEY_UPGRADE_REQUIRED")
                return {"revision":0,"active":False,"seconds":0}
            with patch.multiple(g,CONFIG=config,PENDING=Path(d)/"pair",REPAIR_PENDING=Path(d)/"repair",ROTATION_PENDING=Path(d)/"rotate"),patch.object(g,"Client",return_value=Public()),patch.object(g,"check_identity"),patch.object(g,"status",return_value={"matches":True}),patch.object(g,"management",return_value={}),patch.object(g,"key_management",side_effect=key_state),patch.object(g,"tool_management",return_value={}):
                g.save_config(self.cfg)
                self.assertEqual(g.install(admin,"0"*32,self.cfg),{"matches":True})
                before=len(admin.calls)
                self.assertEqual(g.install(admin,"0"*32,self.cfg),{"matches":True})
                self.assertFalse(any(m=="PUT" for m,_,_ in admin.calls[before:]))
                sql=[data["sql"] for m,p,data in admin.calls if data and "sql" in data]
                self.assertIn(g.CREATE_API_KEY,sql);self.assertIn("INSERT OR IGNORE INTO mcp_api_key(id) VALUES(1)",sql)
                self.assertFalse(any(q.startswith(("DROP","DELETE","UPDATE")) for q in sql))
                self.assertEqual(g.read_config(),self.cfg)
if __name__=="__main__":unittest.main()
