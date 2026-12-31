import hashlib, json, os, pathlib, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
from urllib.parse import urlencode,urlparse,parse_qs

ASSETS=pathlib.Path(__file__).resolve().parents[1]/"overlay/app/src/main/assets/mca"
sys.path.insert(0,str(ASSETS))
from auto_remote import version_ok,tunnel_url,verify_public,REDIRECT,PORT
from remote_mcp import pkce

class TestIntegrated(unittest.TestCase):
    def test_tunnel_parser(self):
        self.assertTrue(version_ok("cloudflared version 2026.10.2 (built...)"))
        self.assertFalse(version_ok("cloudflared version 2026.10.1"))
        self.assertFalse(version_ok("unrecognized"))
        self.assertEqual(tunnel_url("| https://example-abc.trycloudflare.com |"),"https://example-abc.trycloudflare.com")
        self.assertIsNone(tunnel_url("https://fake.trycloudflare.com.evil.test"))
    def test_public_health_requires_exact_resource_and_401(self):
        import io
        from unittest.mock import patch
        from email.message import Message
        base="https://fake.trycloudflare.com"
        class Response(io.BytesIO):
            status=200
        class FakeOpener:
            def __init__(self,resource,denied=True): self.resource=resource;self.denied=denied
            def open(self,req,timeout):
                if req.get_method()=="GET":
                    return Response(json.dumps({"resource":self.resource,"authorization_servers":[base]}).encode())
                if self.denied:
                    headers=Message();headers["WWW-Authenticate"]='Bearer resource_metadata="'+base+'/.well-known/oauth-protected-resource/mcp"'
                    raise urllib.error.HTTPError(req.full_url,401,"unauthorized",headers,io.BytesIO(b""))
                return Response(b'{}')
        for resource,denied,result in [(base+"/mcp",True,True),("https://wrong.invalid/mcp",True,False),(base+"/mcp",False,False)]:
            with patch("auto_remote.urllib.request.build_opener",return_value=FakeOpener(resource,denied)):
                self.assertEqual(verify_public(base),result)
    def test_doh_exact_question_cname_and_public_addresses(self):
        from public_probe import dns_answers
        host="test-tunnel.trycloudflare.com"
        data={"Status":0,"Question":[{"name":host+".","type":1}],"Answer":[
            {"name":host+".","type":5,"data":"alias.example."},
            {"name":"alias.example.","type":1,"data":"104.16.1.1"},
            {"name":"alias.example.","type":1,"data":"127.0.0.1"},
            {"name":"alias.example.","type":1,"data":"10.1.1.1"},
            {"name":"alias.example.","type":1,"data":"224.0.0.1"},
            {"name":"unrelated.example.","type":1,"data":"8.8.8.8"},
        ]}
        self.assertEqual(dns_answers(json.dumps(data).encode(),host,1),["104.16.1.1"])
        self.assertEqual(dns_answers(json.dumps(data).encode(),"wrong.trycloudflare.com",1),[])
        data["Status"]=3
        self.assertEqual(dns_answers(json.dumps(data).encode(),host,1),[])
    def test_dns_fallback_requires_exact_metadata_and_401(self):
        import socket
        from unittest.mock import patch
        from public_probe import PublicVerifier, RESOURCE_PATH
        base="https://test-tunnel.trycloudflare.com"; host=base[8:]
        def failing_fetch(*args):
            raise urllib.error.URLError(socket.gaierror(7,"no address"))
        def direct(h,ip,path,payload=None,**kw):
            self.assertEqual(h,host);self.assertEqual(ip,"104.16.1.1")
            if payload is None:
                return 200,{},json.dumps({"resource":base+"/mcp","authorization_servers":[base]}).encode()
            return 401,{"WWW-Authenticate":"Bearer resource_metadata="+base+RESOURCE_PATH},b""
        v=PublicVerifier()
        with patch("public_probe.system_fetch",return_value=failing_fetch),patch("public_probe.resolve_at",return_value=(["104.16.1.1"],"DOH_RESOLVED")) as resolver,patch("public_probe.direct_fetch",side_effect=direct):
            self.assertTrue(v.check(base));self.assertEqual(v.route,"secure DNS fallback")
            self.assertEqual(resolver.call_args.args[1],host)
        for response in [(200,{},b""),(401,{},b"")]:
            def bad(h,ip,path,payload=None,**kw):
                return direct(h,ip,path,payload) if payload is None else response
            with patch("public_probe.system_fetch",return_value=failing_fetch),patch("public_probe.resolve_at",return_value=(["104.16.1.1"],"DOH_RESOLVED")),patch("public_probe.direct_fetch",side_effect=bad):
                self.assertFalse(PublicVerifier().check(base))
    def test_non_dns_failures_do_not_trigger_resolver(self):
        import ssl
        from unittest.mock import patch
        from public_probe import PublicVerifier
        base="https://test-tunnel.trycloudflare.com"
        def certificate_error(*args):
            raise urllib.error.URLError(ssl.SSLCertVerificationError("bad certificate"))
        with patch("public_probe.system_fetch",return_value=certificate_error),patch("public_probe.resolve_at") as resolver:
            v=PublicVerifier();self.assertFalse(v.check(base));self.assertEqual(v.last,"TLS_CERTIFICATE_ERROR")
            resolver.assert_not_called()
        with patch("public_probe.system_fetch",return_value=lambda *args: (200,{},b'{}')),patch("public_probe.resolve_at") as resolver:
            v=PublicVerifier();self.assertFalse(v.check(base));self.assertEqual(v.last,"METADATA_MISMATCH")
            resolver.assert_not_called()
    def test_doh_bootstrap_preserves_tls_hostname_and_trust(self):
        import ssl
        from unittest.mock import patch
        from public_probe import VerifiedIPConnection,host_for,safe_ip
        c=VerifiedIPConnection("dns.google","8.8.8.8")
        self.assertTrue(c.tls_context.check_hostname)
        self.assertEqual(c.tls_context.verify_mode,ssl.CERT_REQUIRED)
        with patch("public_probe.socket.socket") as sock,patch.object(c.tls_context,"wrap_socket") as wrap:
            c.connect()
            sock.return_value.connect.assert_called_once_with(("8.8.8.8",443))
            wrap.assert_called_once_with(sock.return_value,server_hostname="dns.google")
        self.assertIsNone(safe_ip("192.168.1.1"))
        self.assertIsNone(safe_ip("::ffff:8.8.8.8"))
        for url in ("http://abc.trycloudflare.com","https://abc.trycloudflare.com.evil.test","https://abc.trycloudflare.com/mcp"):
            with self.assertRaises(ValueError):host_for(url)
        with self.assertRaises(ValueError):VerifiedIPConnection("unrelated.example","8.8.8.8")
        with self.assertRaises(ValueError):VerifiedIPConnection("dns.google","127.0.0.1")
    def test_doh_provider_rotation_and_no_insecure_fallback(self):
        import socket
        from unittest.mock import patch
        from public_probe import PublicVerifier,PROVIDERS
        base="https://test-tunnel.trycloudflare.com"
        def dns_error(*args):raise urllib.error.URLError(socket.gaierror(7,"no address"))
        with patch("public_probe.system_fetch",return_value=dns_error),patch("public_probe.resolve_at",return_value=([],"DOH_NO_PUBLIC_ADDRESS")) as resolver,patch("public_probe.direct_fetch") as fetch:
            v=PublicVerifier()
            for _ in range(8):self.assertFalse(v.check(base))
            self.assertEqual([c.args[0] for c in resolver.call_args_list],list(PROVIDERS)*2)
            self.assertEqual([c.args[2] for c in resolver.call_args_list],[1]*4+[28]*4)
            fetch.assert_not_called()
    def test_tunnel_exit_reports_safe_stage_and_exit_code(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            prefix=root/"prefix";(prefix/"bin").mkdir(parents=True)
            executable=prefix/"bin/cloudflared"
            executable.write_text("#!/bin/sh\nif [ \"$1\" = --version ]; then echo 'cloudflared version 2026.12.2'; exit; fi\necho 'PRIVATE_LOG_CONTENT_MUST_NOT_BE_PUBLISHED'\nexit 42\n")
            executable.chmod(0o700)
            env=dict(os.environ,PREFIX=str(prefix),MCA_STATE_DIR=str(root/"state"))
            proc=subprocess.Popen([sys.executable,"-I","-c","import sys; sys.path.insert(0,sys.argv[1]); import auto_remote; raise SystemExit(auto_remote.run())",str(ASSETS)],
                env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                first=json.loads(proc.stdout.readline())
                last=json.loads(proc.stdout.readline())
                self.assertEqual(first["status"],"connecting")
                self.assertEqual(last["status"],"tunnel_failed")
                self.assertIn("42",last["message"])
                self.assertNotIn("PRIVATE_LOG_CONTENT",json.dumps(last))
                self.assertEqual(proc.wait(timeout=10),1)
            finally:
                if proc.poll() is None: proc.kill();proc.wait()
                proc.stdin.close();proc.stdout.close();proc.stderr.close()
    def test_supervisor_ownership_and_mcp(self):
        # Fake the tunnel executable; no network egress and no actual Cloudflare connection.
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            prefix=root/"prefix";(prefix/"bin").mkdir(parents=True)
            executable=prefix/"bin/cloudflared"
            executable.write_text("#!/bin/sh\nif [ \"$1\" = --version ]; then echo 'cloudflared version 2026.10.2'; exit; fi\necho '| https://an-integration-test.trycloudflare.com |'\nexec sleep 120\n")
            executable.chmod(0o700)
            env=dict(os.environ,PREFIX=str(prefix),MCA_STATE_DIR=str(root/"state"))
            proc=subprocess.Popen([sys.executable,"-I","-c","import sys; sys.path.insert(0,sys.argv[1]); import auto_remote; raise SystemExit(auto_remote.run(public_probe=lambda _: True))",str(ASSETS)],
                env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            def read():return json.loads(proc.stdout.readline())
            def send(msg):proc.stdin.write(msg+"\n");proc.stdin.flush()
            def request(path,body=None,auth=None,form=False,origin=None,redirect=True):
                headers={}
                if auth:headers["Authorization"]=auth
                if origin:headers["Origin"]=origin
                if body is not None:
                    body=(urlencode(body) if form else json.dumps(body)).encode()
                    headers["Content-Type"]="application/x-www-form-urlencoded" if form else "application/json"
                req=urllib.request.Request(f"http://127.0.0.1:{PORT}"+path,data=body,headers=headers)
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self,*args,**kwargs):return None
                try:
                    opener=urllib.request.build_opener(NoRedirect()) if not redirect else urllib.request.build_opener()
                    with opener.open(req,timeout=5) as response:
                        return response.status,response.headers,response.read().decode()
                except urllib.error.HTTPError as error:
                    with error:return error.code,error.headers,error.read().decode()
            def rpc(method,params=None,auth=None):
                return request("/mcp",{"jsonrpc":"2.0","id":1,"method":method,"params":params or {}},auth)
            try:
                self.assertEqual(read()["status"],"connecting")
                self.assertEqual(read()["status"],"connecting")
                info=read();self.assertEqual(info["status"],"ready")
                self.assertEqual(info["tools"],21);self.assertFalse(info["armed"])
                self.assertEqual(rpc("tools/list")[0],401)
                self.assertEqual(request("/.well-known/oauth-authorization-server",origin="https://evil.test")[0],403)
                status,_,body=request("/.well-known/oauth-authorization-server")
                self.assertEqual(status,200)
                self.assertTrue(json.loads(body)["authorization_response_iss_parameter_supported"])
                verifier="v"*64
                p=dict(client_id=info["client_id"],redirect_uri=REDIRECT,response_type="code",resource=info["mcp_url"],scope="mca.tools",code_challenge=pkce(verifier),code_challenge_method="S256",state="test-state")
                status,_,body=request("/authorize?"+urlencode(p))
                self.assertEqual(status,200)
                import re
                rid=re.search("name='request' value='([^']+)'",body).group(1)
                status,h,_=request("/authorize",{"request":rid,"pair":info["pairing_code"]},form=True,redirect=False)
                self.assertEqual(status,303)
                query=parse_qs(urlparse(h["Location"]).query)
                self.assertEqual(query["iss"],[info["mcp_url"].removesuffix("/mcp")])
                self.assertEqual(query["state"],["test-state"])
                grant=dict(grant_type="authorization_code",code=query["code"][0],client_id=info["client_id"],
                    client_secret=info["client_secret"],redirect_uri=REDIRECT,code_verifier=verifier,resource=info["mcp_url"])
                status,_,body=request("/token",grant,form=True)
                self.assertEqual(status,200)
                auth="Bearer "+json.loads(body)["access_token"]
                self.assertEqual(request("/token",grant,form=True)[0],400)
                self.assertEqual(rpc("initialize",{"protocolVersion":"2025-11-25"},auth)[0],200)
                status,_,body=rpc("tools/list",auth=auth)
                self.assertEqual(len(json.loads(body)["result"]["tools"]),21)
                status,_,body=rpc("tools/call",{"name":"termux_system_info","arguments":{}},auth)
                self.assertTrue(json.loads(body)["result"]["isError"])
                send("arm");info=read();self.assertTrue(info["armed"])
                self.assertEqual(info["mcp_initialize_count"],1)
                self.assertEqual(info["mcp_tools_list_count"],1)
                self.assertEqual(info["mcp_safe_probe_count"],0)
                status,_,body=rpc("tools/call",{"name":"mobile_ping","arguments":{"nonce":"mca-test"}},auth)
                self.assertFalse(json.loads(body)["result"]["isError"])
                status,_,body=rpc("tools/call",{"name":"termux_system_info","arguments":{}},auth)
                self.assertFalse(json.loads(body)["result"]["isError"])
                send("disarm");info=read();self.assertFalse(info["armed"]);self.assertEqual(info["mcp_safe_probe_count"],1)
                send("stop");self.assertEqual(read()["status"],"stopped");self.assertEqual(read()["status"],"closed")
                self.assertEqual(proc.wait(timeout=10),0)
                self.assertFalse((root/"state/lease.json").exists())
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
                for pipe in (proc.stdin,proc.stdout,proc.stderr):pipe.close()
if __name__=="__main__":unittest.main(verbosity=2)
