"""Strict public MCP verification, with a scoped encrypted DNS fallback.

Only the allocated Quick Tunnel hostname may be resolved by the fallback.
No global DNS or socket settings are changed. TLS SNI and certificate
hostname validation remain bound to the original HTTPS hostname.
"""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlencode

HOST = re.compile(r"[a-z0-9-]{1,63}\.trycloudflare\.com")
RESOURCE_PATH = "/.well-known/oauth-protected-resource/mcp"
PING = b'{"jsonrpc":"2.0","id":1,"method":"ping"}'
PROVIDERS = (
    ("Google", "dns.google", "8.8.8.8", "/resolve"),
    ("Cloudflare", "one.one.one.one", "1.1.1.1", "/dns-query"),
    ("Google IPv6", "dns.google", "2001:4860:4860::8888", "/resolve"),
    ("Cloudflare IPv6", "one.one.one.one", "2606:4700:4700::1111", "/dns-query"),
)


def host_for(base):
    if not isinstance(base, str) or not base.startswith("https://"):
        raise ValueError("Expected Quick Tunnel HTTPS URL.")
    host = base[8:]
    if not HOST.fullmatch(host):
        raise ValueError("Unexpected tunnel hostname.")
    return host


def safe_ip(value):
    if not isinstance(value,str): return None
    try:
        ip = ipaddress.ip_address(value)
        if ip.is_global and not ip.is_multicast and not ip.is_reserved and not ip.is_loopback and not ip.is_link_local:
            if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo):
                return None
            return str(ip)
    except (ValueError, TypeError):
        pass
    return None


def category(error):
    reason = getattr(error, "reason", error)
    if isinstance(reason, socket.gaierror):
        return "DNS_LOOKUP_FAILED"
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "TLS_CERTIFICATE_ERROR"
    if isinstance(reason, ssl.SSLError):
        return "TLS_ERROR"
    if isinstance(reason, TimeoutError):
        return "TIMEOUT"
    if isinstance(reason, (OSError, http.client.HTTPException)):
        return "NETWORK_ERROR"
    return "INVALID_RESPONSE"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class VerifiedIPConnection(http.client.HTTPSConnection):
    """Dial the resolved address, validate TLS for the actual DNS hostname."""
    def __init__(self, host, address, timeout=4):
        address = safe_ip(address)
        if address is None:
            raise ValueError("Non-public address refused.")
        if not HOST.fullmatch(host) and host not in ("dns.google", "one.one.one.one"):
            raise ValueError("Unexpected TLS hostname.")
        self.dial_address = address
        self.tls_context = ssl.create_default_context()
        super().__init__(host, port=443, timeout=timeout, context=self.tls_context)

    def connect(self):
        # The address is numeric; avoid system getaddrinfo even for that step.
        family = socket.AF_INET6 if ":" in self.dial_address else socket.AF_INET
        raw = socket.socket(family, socket.SOCK_STREAM)
        try:
            raw.settimeout(self.timeout)
            raw.connect((self.dial_address, 443))
            self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def direct_fetch(host, address, path, payload=None, *, accept="application/json"):
    conn = VerifiedIPConnection(host, address)
    try:
        headers = {"Accept": accept, "Connection": "close"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        conn.request("GET" if payload is None else "POST", path, body=payload, headers=headers)
        with conn.getresponse() as response:
            return response.status, response.headers, response.read(16385) if payload is None else b""
    finally:
        conn.close()


def system_fetch(base):
    # Use the Android resolver and ordinary HTTPS validation initially.
    opener = urllib.request.build_opener(NoRedirect())
    def fetch(path, payload=None):
        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base+path, data=payload, headers=headers)
        try:
            with opener.open(req, timeout=5) as response:
                return response.status, response.headers if payload is not None else {}, response.read(16385) if payload is None else b""
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers, b""
    return fetch


def verify_with(fetch, base):
    try:
        status, _, raw = fetch(RESOURCE_PATH)
        if status!=200:
            return False, "METADATA_HTTP_"+str(status)
        if len(raw)>16384:
            return False, "METADATA_OVERSIZED"
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("resource")!=base+"/mcp" or data.get("authorization_servers")!=[base]:
            return False, "METADATA_MISMATCH"
        status, headers, _ = fetch("/mcp", PING)
        if status!=401:
            return False, "MCP_HTTP_"+str(status)
        if base+RESOURCE_PATH not in headers.get("WWW-Authenticate",""):
            return False, "AUTH_CHALLENGE_MISMATCH"
        return True, "HTTPS_VERIFIED"
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError) as error:
        return False, category(error)


def dns_answers(raw, host, qtype):
    """Accept only answers for the exact question and its bounded CNAME chain."""
    if len(raw)>16384:
        return []
    try:
        data=json.loads(raw)
        if data.get("Status")!=0 or data.get("TC") is True or len(data.get("Question",[]))!=1:
            return []
        q=data["Question"][0]
        if q.get("name","").lower().rstrip(".")!=host or q.get("type")!=qtype:
            return []
        records=data.get("Answer",[])
        if not isinstance(records,list) or len(records)>64:
            return []
        names={host}
        for _ in range(8):
            more={r.get("data","").lower().rstrip(".") for r in records if isinstance(r,dict)
                  and r.get("type")==5 and isinstance(r.get("name"),str) and isinstance(r.get("data"),str)
                  and r["name"].lower().rstrip(".") in names}
            if more<=names:
                break
            names.update(more)
        out=[]
        for r in records:
            if not isinstance(r,dict) or r.get("type")!=qtype or not isinstance(r.get("name"),str) or r["name"].lower().rstrip(".") not in names:
                continue
            ip=safe_ip(r.get("data"))
            if ip and ipaddress.ip_address(ip).version==(4 if qtype==1 else 6) and ip not in out:
                out.append(ip)
                if len(out)==4: break
        return out
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
        return []


def resolve_at(provider, host, qtype):
    if not HOST.fullmatch(host):
        raise ValueError("Only the allocated tunnel name is allowed.")
    name, dns_host, ip, path=provider
    query=path+"?"+urlencode({"name":host,"type":qtype})
    try:
        status, _, raw=direct_fetch(dns_host,ip,query,accept="application/dns-json")
        if status!=200:
            return [], "DOH_HTTP_"+str(status)
        answers=dns_answers(raw,host,qtype)
        return (answers,"DOH_RESOLVED") if answers else ([], "DOH_NO_PUBLIC_ADDRESS")
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError) as error:
        return [], "DOH_"+category(error)


class PublicVerifier:
    def __init__(self, report=lambda _:None):
        self.report=report
        self.last="NOT_CHECKED"
        self.route="system DNS"
        self.base=None
        self.step=0
        self.addresses=[]
        self.address_index=0
        self.dns_failed=False

    def check(self, base):
        host=host_for(base)
        if self.base!=base:
            self.base=base
            self.step=0
            self.addresses=[]
            self.address_index=0
            self.dns_failed=False
            self.route="system DNS"
        if not self.dns_failed:
            ok,self.last=verify_with(system_fetch(base),base)
            if ok or self.last!="DNS_LOOKUP_FAILED":
                return ok
            self.dns_failed=True
            self.report("Android DNS lookup failed. Trying encrypted DNS for this tunnel only.")
        # One resolver/type per call; bounded session retries. Try A on both
        # providers first, then AAAA, with IPv6 bootstrap if IPv4 is unavailable.
        if not self.addresses:
            if self.step>=len(PROVIDERS)*2:
                self.step=0
            provider=PROVIDERS[self.step % len(PROVIDERS)]
            qtype=1 if self.step<len(PROVIDERS) else 28
            self.step+=1
            self.report("Resolving tunnel with "+provider[0]+" secure DNS.")
            self.addresses,self.last=resolve_at(provider,host,qtype)
            self.address_index=0
            if not self.addresses:
                return False
        ip=self.addresses[self.address_index]
        self.address_index+=1
        if self.address_index>=len(self.addresses):
            self.addresses=[]
        self.report("Secure DNS resolved the tunnel. Checking HTTPS certificate and MCP authorization.")
        ok,self.last=verify_with(lambda path,payload=None:direct_fetch(host,ip,path,payload),base)
        if ok:
            self.route="secure DNS fallback"
        return ok


def verify_public(base):
    """One attempt with the same strict validation used by the supervisor."""
    return PublicVerifier().check(base)
