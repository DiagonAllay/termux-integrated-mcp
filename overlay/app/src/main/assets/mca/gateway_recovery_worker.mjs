// Temporary maintenance deployment for owner-confirmed recovery only.
// No public MCP/OAuth/device tools while this version is active.
const MARKER="MCA-GATEWAY-PROOF-V1", enc=new TextEncoder();
const valid=x=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
const response=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{"Content-Type":"application/json","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}});
async function equal(a,b){
  if(!valid(a)||!valid(b))return false;
  const x=new Uint8Array(await crypto.subtle.digest("SHA-256",enc.encode(a)));
  const y=new Uint8Array(await crypto.subtle.digest("SHA-256",enc.encode(b)));
  let d=0;for(let i=0;i<x.length;i++)d|=x[i]^y[i];return d===0;
}
async function body(req){
  if(!(req.headers.get("Content-Type")||"").toLowerCase().startsWith("application/json")||!req.body)throw Error();
  const r=req.body.getReader();let size=0;const chunks=[];
  try{for(;;){const {done,value}=await r.read();if(done)break;size+=value.length;if(size>1024){await r.cancel();throw Error();}chunks.push(value);}}
  finally{r.releaseLock();}
  const data=new Uint8Array(size);let off=0;for(const c of chunks){data.set(c,off);off+=c.length;}
  const p=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(data));
  if(!p||typeof p!=="object"||Array.isArray(p))throw Error();
  return p;
}
const row=(db,sql,...args)=>db.prepare(sql).bind(...args).first();
const tables=["oauth_requests","oauth_codes","oauth_tokens","probe_job","mca_tool_job","mca_tool_session"];
export default {async fetch(req,env){
  try{
    const u=new URL(req.url),db=env.DB;
    if(u.origin!==env.BASE || (req.headers.get("Origin")&&req.headers.get("Origin")!==env.BASE))return response({error:"wrong_origin"},403);
    const marker=await row(db,"SELECT marker FROM gateway_marker WHERE id=1");
    if(marker?.marker!==MARKER)return response({error:"proof_mismatch"},409);
    if(u.pathname==="/health"&&req.method==="GET")return response({ok:true,marker:MARKER});
    if(!["/device/recovery/status","/device/recovery/reset"].includes(u.pathname))return response({error:"gateway_recovery_maintenance"},503);
    const header=req.headers.get("Authorization")||"";
    if(req.method!=="POST"||!header.startsWith("Bearer ")||!await equal(header.slice(7),env.DEVICE_KEY))return response({error:"unauthorized"},401);
    const p=await body(req),current=await row(db,"SELECT hash FROM pairing WHERE id=1");
    if(!current||!valid(p.next))return response({error:"invalid_request"},400);
    const reply=async()=>response({version:1,marker:MARKER,state:(await row(db,"SELECT hash FROM pairing WHERE id=1"))?.hash===p.next?"reset":"locked"});
    if(u.pathname.endsWith("/status")&&Object.keys(p).length===1)return reply();
    if(!u.pathname.endsWith("/reset")||Object.keys(p).length!==2||!valid(p.previous)||p.previous===p.next)return response({error:"invalid_request"},400);
    // Repeated requests after a committed reset are read-only, even if the first response was lost.
    if(current.hash===p.next)return reply();
    if(current.hash!==p.previous)return response({error:"recovery_conflict"},409);
    const t=Math.floor(Date.now()/1000);
    // Atomic CAS across all changes. The guard remains true until the LAST statement.
    // In particular the MCP API-key table and other policy settings are never written.
    const guard=" EXISTS(SELECT 1 FROM pairing WHERE id=1 AND hash=?)";
    const statements=[
      db.prepare("UPDATE gateway_policy SET generation=generation+1,revision=revision+1,last_renew=? WHERE id=1 AND"+guard).bind(t,p.previous),
      ...tables.map(name=>db.prepare("DELETE FROM "+name+" WHERE"+guard).bind(p.previous)),
      db.prepare("UPDATE pairing SET hash=?,expires=?+(SELECT pair_seconds FROM gateway_policy WHERE id=1),used=0,failures=0 WHERE id=1 AND hash=? RETURNING id").bind(p.next,t,p.previous)
    ];
    const result=await db.batch(statements);
    if(!result.at(-1)?.results?.length && (await row(db,"SELECT hash FROM pairing WHERE id=1"))?.hash!==p.next)return response({error:"recovery_conflict"},409);
    return reply();
  }catch{return response({error:"recovery_request_failed"},400);}
}};
