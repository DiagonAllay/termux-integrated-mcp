// Single-owner, proof-only MCP gateway. No Android tools or user data are exposed.
const MARKER="MCA-GATEWAY-PROOF-V1", SCOPE="mca.probe", CLIENT="mca-owner";
const REDIRECT="https://chatgpt.com/connector_platform_oauth_redirect";
const PROTOCOLS=["2025-11-25","2025-06-18","2025-03-26","2024-11-05"];
const MAX=16384;
const encoder=new TextEncoder();
const now=()=>Math.floor(Date.now()/1000);
const hex=b=>Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");
const random=()=>hex(crypto.getRandomValues(new Uint8Array(32)));
const digest=async s=>new Uint8Array(await crypto.subtle.digest("SHA-256",encoder.encode(s)));
const hash=async s=>hex(await digest(s));
const pkce=async s=>btoa(String.fromCharCode(...await digest(s))).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
async function equal(a,b) {
  if(typeof a!=="string"||typeof b!=="string"||a.length>512||b.length<32||b.length>512)return false;
  const x=await digest(a),y=await digest(b);let d=0;for(let i=0;i<x.length;i++)d|=x[i]^y[i];return d===0;
}
function response(body,status=200,headers={}){
  return new Response(body==null?null:JSON.stringify(body),{status,headers:{"Content-Type":"application/json","Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",...headers}});
}
function challenge(base){return response({error:"unauthorized"},401,{"WWW-Authenticate":'Bearer resource_metadata="'+base+'/.well-known/oauth-protected-resource/mcp", scope="'+SCOPE+'"'});}
function rpc(id,result){return response({jsonrpc:"2.0",id,result});}
function rpcError(id,code,message){return response({jsonrpc:"2.0",id,error:{code,message}});}
function toolError(id,message){return rpc(id,{content:[{type:"text",text:message}],isError:true});}
function args(p){
  let out=Object.create(null);
  for (const [k,v] of p){if(Object.hasOwn(out,k)||k.length>64||v.length>2048)throw Error("form");out[k]=v;}
  return out;
}
async function read(request){
  if(!request.body)throw Error("body");
  const reader=request.body.getReader();let n=0;const chunks=[];
  try{for(;;){const {value,done}=await reader.read();if(done)break;n+=value.length;if(n>MAX){await reader.cancel();throw Error("size");}chunks.push(value);}}
  finally{reader.releaseLock();}
  const all=new Uint8Array(n);let off=0;for(const c of chunks){all.set(c,off);off+=c.length;}
  return new TextDecoder("utf-8",{fatal:true}).decode(all);
}
async function form(req){
  if(!(req.headers.get("Content-Type")||"").toLowerCase().startsWith("application/x-www-form-urlencoded"))throw Error("form");
  return args(new URLSearchParams(await read(req)));
}
async function json(req){
  if(!(req.headers.get("Content-Type")||"").toLowerCase().startsWith("application/json"))throw Error("json");
  const x=JSON.parse(await read(req));if(!x||typeof x!=="object"||Array.isArray(x))throw Error("json");return x;
}
const row=(db,sql,...params)=>db.prepare(sql).bind(...params).first();
const run=(db,sql,...params)=>db.prepare(sql).bind(...params).run();
const bearer=req=>{const a=req.headers.get("Authorization")||"";return a.startsWith("Bearer ")?a.slice(7):"";};
function meta(base){return {issuer:base,authorization_response_iss_parameter_supported:true,authorization_endpoint:base+"/authorize",token_endpoint:base+"/token",response_types_supported:["code"],grant_types_supported:["authorization_code","refresh_token"],code_challenge_methods_supported:["S256"],token_endpoint_auth_methods_supported:["client_secret_basic","client_secret_post"],scopes_supported:[SCOPE]};}
function protectedMeta(base){return {resource:base+"/mcp",authorization_servers:[base],scopes_supported:[SCOPE],bearer_methods_supported:["header"]};}
const validHex=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
// A separate, opt-in owner key; never usable at OAuth or device-management routes.
const validAPIKey=x=>typeof x==="string"&&/^mca_[0-9a-f]{64}$/.test(x);
const KEY_DAYS=[7,30,90];
async function apiKeyStatus(db){
  const v=await row(db,"SELECT revision,hash,expires FROM mcp_api_key WHERE id=1");
  if(!v||!Number.isSafeInteger(v.revision))throw Error("key policy");
  const seconds=v.hash?Math.max(0,v.expires-now()):0;
  return response({version:1,marker:MARKER,revision:v.revision,active:seconds>0,seconds});
}
async function manageAPIKey(p,db,u){
  const marker=await row(db,"SELECT marker FROM gateway_marker WHERE id=1");
  if(marker?.marker!==MARKER)return response({error:"proof_mismatch"},409);
  if(u.pathname==="/device/keys/status"&&Object.keys(p).length===0)return await apiKeyStatus(db);
  if(!Number.isSafeInteger(p.revision)||p.revision<0)return response({error:"invalid_request"},400);
  let changed;
  if(u.pathname==="/device/keys/rotate"&&Object.keys(p).length===3&&validHex(p.hash)&&KEY_DAYS.includes(p.days)){
    changed=await row(db,"UPDATE mcp_api_key SET hash=?,expires=?,revision=revision+1 WHERE id=1 AND revision=? RETURNING revision",p.hash,now()+p.days*86400,p.revision);
  }else if(u.pathname==="/device/keys/revoke"&&Object.keys(p).length===2&&p.confirm==="REVOKE"){
    changed=await row(db,"UPDATE mcp_api_key SET hash=NULL,expires=0,revision=revision+1 WHERE id=1 AND revision=? RETURNING revision",p.revision);
  }else return response({error:"invalid_request"},400);
  if(!changed)return response({error:"stale_key_settings"},409);
  return await apiKeyStatus(db);
}
async function apiKeyHash(req,env){
  const key=bearer(req);if(!validAPIKey(key))return null;
  const h=await hash(key);
  return await row(env.DB,"SELECT id FROM mcp_api_key WHERE id=1 AND hash=? AND expires>?",h,now())?h:null;
}
const LIMITS={pair_seconds:[900,1800,3600,7200],access_seconds:[300,900,1800],refresh_seconds:[3600,21600,43200,86400],code_seconds:[90,180,300],probe_enabled:[0,1]};
const validSettings=p=>Object.keys(LIMITS).every(k=>LIMITS[k].includes(p[k]));
async function policy(db){
  const v=await row(db,"SELECT revision,generation,pair_seconds,access_seconds,refresh_seconds,code_seconds,probe_enabled,last_renew FROM gateway_policy WHERE id=1");
  if(!v||!validSettings(v)||!Number.isSafeInteger(v.revision)||!Number.isSafeInteger(v.generation))throw Error("policy");
  return v;
}
function visiblePolicy(v){const out={revision:v.revision};for(const k of Object.keys(LIMITS))out[k]=v[k];return out;}
async function manage(req,p,db,t,u){
  const m=await row(db,"SELECT marker FROM gateway_marker WHERE id=1");
  if(m?.marker!==MARKER)return response({error:"proof_mismatch"},409);
  let v=await policy(db);
  const result=async()=>{
    v=await policy(db);
    const counts=await row(db,"SELECT (SELECT count(*) FROM oauth_requests WHERE expires>?) AS requests,(SELECT count(*) FROM oauth_codes WHERE expires>?) AS codes,(SELECT count(*) FROM oauth_tokens WHERE kind='access' AND expires>?) AS access,(SELECT count(*) FROM oauth_tokens WHERE kind='refresh' AND expires>?) AS refresh",t,t,t,t);
    const events={};
    for(const event of EVENTS){
      const e=await row(db,"SELECT n,last_seen FROM oauth_diag WHERE event=?",event);
      if(e)events[event]={count:e.n,last_seen:e.last_seen};
    }
    return response({version:2,marker:MARKER,settings:visiblePolicy(v),counts,events});
  };
  if(u.pathname.endsWith("/status")){
    if(Object.keys(p).length!==0)return response({error:"invalid_request"},400);
    return await result();
  }
  if(u.pathname.endsWith("/settings")){
    if(Object.keys(p).length!==6||!validSettings(p)||!Number.isSafeInteger(p.revision))return response({error:"invalid_request"},400);
    const updated=await row(db,"UPDATE gateway_policy SET revision=revision+1,pair_seconds=?,access_seconds=?,refresh_seconds=?,code_seconds=?,probe_enabled=? WHERE id=1 AND revision=? RETURNING revision",
      p.pair_seconds,p.access_seconds,p.refresh_seconds,p.code_seconds,p.probe_enabled,p.revision);
    if(!updated)return response({error:"stale_settings"},409);
    return await result();
  }
  if(u.pathname.endsWith("/revoke")){
    if(Object.keys(p).length!==1||p.confirm!=="REVOKE")return response({error:"invalid_request"},400);
    // Transactional reset; generation guards against an in-flight grant issuing credentials afterward.
    await db.batch([
      db.prepare("UPDATE gateway_policy SET generation=generation+1,revision=revision+1 WHERE id=1"),
      db.prepare("UPDATE pairing SET used=1 WHERE id=1"),
      db.prepare("DELETE FROM oauth_requests"),
      db.prepare("DELETE FROM oauth_codes"),
      db.prepare("DELETE FROM oauth_tokens"),
      db.prepare("DELETE FROM probe_job")
    ]);
    return await result();
  }
  return response({error:"not_found"},404);
}
async function authorized(req,env){
  const token=bearer(req);if(!validHex(token))return false;
  return !!await row(env.DB,"SELECT hash FROM oauth_tokens WHERE hash=? AND kind='access' AND expires>?",await hash(token),now());
}
async function clientOK(req,p,env){
  let id=p.client_id||"",secret=p.client_secret||"";
  const h=req.headers.get("Authorization")||"";
  if(h){
    if(!h.startsWith("Basic ")||id||secret||h.length>1200)return false;
    try{const s=atob(h.slice(6)),i=s.indexOf(":");if(i<0)return false;id=decodeURIComponent(s.slice(0,i));secret=decodeURIComponent(s.slice(i+1));}catch{return false;}
  }
  return id===CLIENT&&await equal(secret,env.CLIENT_SECRET);
}
async function issue(env,v){
  const access=random(),refresh=random();
  await run(env.DB,"DELETE FROM oauth_tokens WHERE expires<=?",now());
  // At most a few recent tokens for this single-owner, isolated proof.
  const n=await row(env.DB,"SELECT count(*) AS n FROM oauth_tokens");
  if(n.n>=32)throw Error("token limit");
  const inserted=await row(env.DB,"INSERT INTO oauth_tokens SELECT ?,?,? FROM gateway_policy WHERE id=1 AND generation=? UNION ALL SELECT ?,?,? FROM gateway_policy WHERE id=1 AND generation=? RETURNING hash",
    await hash(access),"access",now()+v.access_seconds,v.generation,await hash(refresh),"refresh",now()+v.refresh_seconds,v.generation);
  if(!inserted)throw Error("revoked");
  return response({access_token:access,refresh_token:refresh,token_type:"Bearer",expires_in:v.access_seconds,scope:SCOPE});
}
// Fixed event labels only; never record OAuth parameters, credentials or request bodies.
const EVENTS=new Set(["authorize_ok","code_issued","token_received","token_invalid_client","token_invalid_target","token_bad_code","token_bad_redirect","token_bad_verifier","token_unknown_code","token_expired_code","token_pkce_mismatch","token_invalid_grant","token_issued","token_form_error","token_origin_rejected","token_issue_error","mcp_initialize","mcp_tools_list"]);
async function trace(env,event){
  if(!EVENTS.has(event))return;
  try{await run(env.DB,"INSERT INTO oauth_diag(event,n,last_seen) VALUES(?,1,?) ON CONFLICT(event) DO UPDATE SET n=n+1,last_seen=excluded.last_seen",event,now());}catch{}
}
const TOOL={name:"mobile_ping",description:"Test the actual phone connection with a random, harmless challenge. No device data or commands.",inputSchema:{type:"object",properties:{},additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false}};
async function oauth(req,u,env){
  const db=env.DB,base=env.BASE,t=now();
  const v=await policy(db);
  if(u.pathname==="/authorize"&&req.method==="GET"){
    const p=args(u.searchParams);
    if(p.client_id!==CLIENT||p.redirect_uri!==REDIRECT||p.response_type!=="code"||
        (p.resource!==undefined&&p.resource!==base+"/mcp")||(p.scope!==undefined&&p.scope!==SCOPE)||
        p.code_challenge_method!=="S256"||!/^[A-Za-z0-9_-]{43}$/.test(p.code_challenge||"")||
        !p.state||p.state.length>1024)return response({error:"invalid_request"},400);
    const pair=await row(db,"SELECT expires,used,failures FROM pairing WHERE id=1");
    if(!pair||pair.expires<=t||pair.used||pair.failures>=8)return response({error:"pairing_unavailable"},403);
    await run(db,"DELETE FROM oauth_requests WHERE expires<=?",t);
    const id=random();
    const added=await row(db,"INSERT INTO oauth_requests SELECT ?,?,?,? WHERE (SELECT count(*) FROM oauth_requests)<32 AND EXISTS (SELECT 1 FROM gateway_policy WHERE id=1 AND generation=?) RETURNING id",id,p.state,p.code_challenge,t+300,v.generation);
    if(!added)return response({error:"temporarily_unavailable"},503);
    await trace(env,"authorize_ok");
    return new Response("<!doctype html><meta name='viewport' content='width=device-width'><title>Termux MCP proof</title><style>body{font:18px system-ui;max-width:32rem;margin:3rem auto;padding:1rem}input,button{font:inherit;padding:.6rem;margin:.5rem 0;width:100%;box-sizing:border-box}</style><h1>Pair your Termux connection</h1><p>One harmless ping only. No files, commands or mobile data are shared.</p><form method='post' action='/authorize'><input type='hidden' name='request' value='"+id+"'><label>Private pairing code<input name='pair' type='password' required autocomplete='off'></label><button>Authorize test connection</button></form>",{headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store","Referrer-Policy":"same-origin","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'","X-Content-Type-Options":"nosniff"}});
  }
  if(u.pathname==="/authorize"&&req.method==="POST"){
    if(req.headers.get("Origin")!==base)return response({error:"origin_rejected"},403);
    const p=await form(req);if(!validHex(p.request)||!validHex(p.pair))return response({error:"invalid_request"},400);
    const tx=await row(db,"DELETE FROM oauth_requests WHERE id=? AND expires>? RETURNING state,challenge",p.request,t);
    if(!tx)return response({error:"invalid_request"},400);
    const claimed=await row(db,"UPDATE pairing SET used=1 WHERE id=1 AND used=0 AND failures<8 AND expires>? AND hash=? AND EXISTS(SELECT 1 FROM gateway_policy WHERE id=1 AND generation=?) RETURNING id",t,await hash(p.pair),v.generation);
    if(!claimed){await run(db,"UPDATE pairing SET failures=failures+1 WHERE id=1 AND used=0 AND failures<8 AND expires>?",t);return response({error:"pairing_denied"},403);}
    const code=random();
    const added=await row(db,"INSERT INTO oauth_codes SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM gateway_policy WHERE id=1 AND generation=?) RETURNING hash",await hash(code),tx.challenge,t+v.code_seconds,v.generation);
    if(!added)return response({error:"revoked"},403);
    await trace(env,"code_issued");
    const redirect=new URL(REDIRECT);redirect.searchParams.set("code",code);redirect.searchParams.set("state",tx.state);redirect.searchParams.set("iss",base);
    return new Response(null,{status:303,headers:{Location:redirect.href,"Cache-Control":"no-store","Referrer-Policy":"no-referrer"}});
  }
  if(u.pathname==="/token"&&req.method==="POST"){
    let p;
    try{p=await form(req);}catch{await trace(env,"token_form_error");return response({error:"invalid_request"},400);}
    // An unsupported grant can prove a rotated client secret without issuing tokens.
    if(p.grant_type==="mca_credential_probe")return await clientOK(req,p,env)?response({error:"unsupported_grant_type"},400):response({error:"invalid_client"},401);
    await trace(env,"token_received");
    if(!await clientOK(req,p,env)){await trace(env,"token_invalid_client");return response({error:"invalid_client"},401);}
    if((p.resource!==undefined&&p.resource!==base+"/mcp")||(p.scope!==undefined&&p.scope!==SCOPE)){await trace(env,"token_invalid_target");return response({error:"invalid_target"},400);}
    if(p.grant_type==="authorization_code"){
      if(!validHex(p.code)){await trace(env,"token_bad_code");return response({error:"invalid_grant"},400);}
      if(p.redirect_uri!==REDIRECT){await trace(env,"token_bad_redirect");return response({error:"invalid_grant"},400);}
      if(!/^[A-Za-z0-9._~-]{43,128}$/.test(p.code_verifier||"")){await trace(env,"token_bad_verifier");return response({error:"invalid_grant"},400);}
      const codeHash=await hash(p.code), verifierHash=await pkce(p.code_verifier);
      const code=await row(db,"DELETE FROM oauth_codes WHERE hash=? AND challenge=? AND expires>? RETURNING hash",codeHash,verifierHash,t);
      if(!code){
        const prior=await row(db,"SELECT challenge,expires FROM oauth_codes WHERE hash=?",codeHash);
        await trace(env,!prior?"token_unknown_code":prior.expires<=t?"token_expired_code":"token_pkce_mismatch");
        return response({error:"invalid_grant"},400);
      }
    }else if(p.grant_type==="refresh_token"){
      if(!validHex(p.refresh_token)||!await row(db,"DELETE FROM oauth_tokens WHERE hash=? AND kind='refresh' AND expires>? RETURNING hash",await hash(p.refresh_token),t)){await trace(env,"token_invalid_grant");return response({error:"invalid_grant"},400);}
    }else return response({error:"unsupported_grant_type"},400);
    try{const result=await issue(env,v);await trace(env,"token_issued");return result;}
    catch{await trace(env,"token_issue_error");return response({error:"server_error"},500);}
  }
  return response({error:"method_not_allowed"},405);
}
async function device(req,u,env){
  if(req.method!=="POST")return response({error:"method_not_allowed"},405);
  if(!await equal(bearer(req),env.DEVICE_KEY))return response({error:"unauthorized"},401);
  const p=await json(req),db=env.DB,t=now();
  if(u.pathname.startsWith("/device/keys/"))return await manageAPIKey(p,db,u);
  if(u.pathname.startsWith("/device/manage/"))return await manage(req,p,db,t,u);
  // Device-only pairing management. No OAuth token or public request can renew.
  if(u.pathname==="/device/pair/status" || u.pathname==="/device/pair/renew"){
    const marker=await row(db,"SELECT marker FROM gateway_marker WHERE id=1");
    if(marker?.marker!==MARKER)return response({error:"proof_mismatch"},409);
    const status=async candidate=>{
      const v=await row(db,"SELECT hash,expires,used,failures FROM pairing WHERE id=1");
      if(!v)return response({error:"pair_missing"},409);
      return response({version:1,marker:MARKER,matches:v.hash===candidate,
        state:v.used?"used":v.failures>=8?"locked":v.expires<=t?"expired":"available",
        seconds:Math.max(0,v.expires-t)});
    };
    if(u.pathname.endsWith("/status")){
      if(Object.keys(p).length!==1||!validHex(p.hash))return response({error:"invalid_request"},400);
      return await status(p.hash);
    }
    if(Object.keys(p).length!==3||!validHex(p.previous)||!validHex(p.next)||p.previous===p.next||
       !["auto","manual"].includes(p.mode))return response({error:"invalid_request"},400);
    // Auto-renew expired, unused, not locked codes only. Manual renewal is local user intent.
    // Atomic compare-and-swap; no arbitrary database writes, no token changes.
    const v=await policy(db);
    const updated=await db.batch([
      db.prepare("UPDATE pairing SET hash=?,expires=?,used=0,failures=0 WHERE id=1 AND hash=? AND EXISTS(SELECT 1 FROM gateway_policy WHERE id=1 AND revision=? AND last_renew<=?) AND ((?='auto' AND used=0 AND failures<8 AND expires<=?) OR ?='manual') RETURNING id")
      .bind(p.next,t+v.pair_seconds,p.previous,v.revision,t-10,p.mode,t,p.mode),
      db.prepare("UPDATE gateway_policy SET last_renew=? WHERE id=1 AND EXISTS(SELECT 1 FROM pairing WHERE id=1 AND hash=?)").bind(t,p.next)
    ]);
    if(!updated[0]?.results?.length)return response({error:"pair_conflict_or_cooldown"},409);
    return await status(p.next);
  }
  if(u.pathname==="/device/poll"){
    if(Object.keys(p).length)return response({error:"invalid_request"},400);
    if(!(await policy(db)).probe_enabled)return response({job:null});
    const claim=random();
    const item=await row(db,"UPDATE probe_job SET state='claimed',claim=? WHERE slot=1 AND state='queued' AND expires>? RETURNING id,challenge,claim",claim,t);
    return response({job:item||null});
  }
  if(u.pathname==="/device/result"){
    if(Object.keys(p).length!==3||!validHex(p.id)||!validHex(p.challenge)||!validHex(p.claim))return response({error:"invalid_request"},400);
    const done=await row(db,"UPDATE probe_job SET state='done' WHERE slot=1 AND id=? AND challenge=? AND claim=? AND state='claimed' AND expires>? RETURNING id",p.id,p.challenge,p.claim,t);
    return done?response({ok:true}):response({error:"stale_claim"},409);
  }
  return response({error:"not_found"},404);
}
async function mcp(req,env,keyMode=false){
  let keyHash=null;
  if(keyMode){
    keyHash=await apiKeyHash(req,env);
    if(!keyHash)return response({error:"unauthorized"},401,{"WWW-Authenticate":"Bearer"});
  }else if(!await authorized(req,env))return challenge(env.BASE);
  if(req.method!=="POST")return response(null,405,{Allow:"POST"});
  const msg=await json(req);const id=msg.id;
  if(msg.jsonrpc!=="2.0"||typeof msg.method!=="string"||("id" in msg&&!(typeof id==="string"||Number.isInteger(id))))return rpcError(null,-32600,"Invalid request");
  const p=msg.params??{};
  if(!p||typeof p!=="object"||Array.isArray(p))return rpcError(id??null,-32602,"Invalid params");
  if(!("id" in msg))return response(null,202);
  if(msg.method==="initialize"){await trace(env,"mcp_initialize");return rpc(id,{protocolVersion:PROTOCOLS.includes(p.protocolVersion)?p.protocolVersion:PROTOCOLS[0],capabilities:{tools:{listChanged:false}},serverInfo:{name:"Termux MCA gateway proof",version:"0.1.0"}});}
  if(msg.method==="ping")return rpc(id,{});
  if(msg.method==="tools/list"){await trace(env,"mcp_tools_list");return rpc(id,{tools:(await policy(env.DB)).probe_enabled?[TOOL]:[]});}
  if(msg.method!=="tools/call")return rpcError(id,-32601,"Method not found");
  if(p.name!==TOOL.name||Object.keys(p.arguments??{}).length)return rpcError(id,-32602,"Only the harmless mobile_ping proof is enabled");
  const db=env.DB,t=now(),job=random(),nonce=random();
  if(!(await policy(db)).probe_enabled)return toolError(id,"Phone probe disabled by owner.");
  await run(db,"DELETE FROM probe_job WHERE expires<=?",t);
  // Recheck key validity at the atomic enqueue boundary, including rotation/revocation races.
  const inserted=keyMode?await row(db,"INSERT OR IGNORE INTO probe_job(slot,id,challenge,state,expires) SELECT 1,?,?,'queued',? WHERE EXISTS(SELECT 1 FROM mcp_api_key WHERE id=1 AND hash=? AND expires>?) AND EXISTS(SELECT 1 FROM gateway_policy WHERE id=1 AND probe_enabled=1) RETURNING id",job,nonce,t+25,keyHash,now()):await row(db,"INSERT OR IGNORE INTO probe_job(slot,id,challenge,state,expires) VALUES(1,?,?,'queued',?) RETURNING id",job,nonce,t+25);
  if(!inserted)return toolError(id,"A phone probe is already pending. Try later.");
  try{
    // The phone only acknowledges this fixed random challenge. No commands or data.
    for(let i=0;i<12;i++){
      const res=await row(db,"SELECT state FROM probe_job WHERE slot=1 AND id=? AND expires>?",job,now());
      if(res?.state==="done")return rpc(id,{content:[{type:"text",text:JSON.stringify({ok:true,result:"PHONE_ROUND_TRIP_OK",challenge:nonce})}],isError:false});
      if(!res)break;
      await new Promise(resolve=>setTimeout(resolve,1000));
    }
    return toolError(id,"Phone did not acknowledge the probe in time. No action executed.");
  }finally{await run(db,"DELETE FROM probe_job WHERE slot=1 AND id=?",job);}
}
export default {async fetch(req,env){
  try{
    const u=new URL(req.url);
    if(u.origin!==env.BASE)return response({error:"wrong_host"},400);
    const origin=req.headers.get("Origin");
    if(origin&&origin!==env.BASE){if(u.pathname==="/token")await trace(env,"token_origin_rejected");return response({error:"origin_rejected"},403);}
    if(u.pathname==="/health"&&req.method==="GET"){
      const m=await row(env.DB,"SELECT marker FROM gateway_marker WHERE id=1");
      return m?.marker===MARKER?response({ok:true,marker:MARKER}):response({ok:false},503);
    }
    if(u.pathname==="/.well-known/oauth-authorization-server"&&req.method==="GET")return response(meta(env.BASE));
    if(["/.well-known/oauth-protected-resource","/.well-known/oauth-protected-resource/mcp"].includes(u.pathname)&&req.method==="GET")return response(protectedMeta(env.BASE));
    if(["/authorize","/token"].includes(u.pathname))return await oauth(req,u,env);
    if(u.pathname.startsWith("/device/"))return await device(req,u,env);
    if(u.pathname==="/mcp")return await mcp(req,env);
    if(u.pathname==="/mcp-key")return await mcp(req,env,true);
    return response({error:"not_found"},404);
  }catch{return response({error:"request_failed"},400);}
}};
