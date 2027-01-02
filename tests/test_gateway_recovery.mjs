import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import recovery from "../overlay/app/src/main/assets/mca/gateway_recovery_worker.mjs";
import worker from "../overlay/app/src/main/assets/mca/gateway_pair_worker.mjs";
const db=new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("./gateway_schema.sql",import.meta.url),"utf8"));
const hash=s=>createHash("sha256").update(s).digest("hex");
const base="https://proof.example.com",oldKey="a".repeat(64),newKey="b".repeat(64),oldPair="c".repeat(64),newPair="d".repeat(64),oldSecret="e".repeat(64),newSecret="f".repeat(64),apiKey="mca_"+"1".repeat(64),oldAccess="2".repeat(64);
const t=Math.floor(Date.now()/1000);
db.prepare("INSERT INTO pairing VALUES(1,?,?,1,4)").run(hash(oldPair),t+120);
db.prepare("UPDATE mcp_api_key SET revision=9,hash=?,expires=?").run(hash(apiKey),t+3600);
db.prepare("INSERT INTO oauth_tokens VALUES(?,?,?)").run(hash(oldAccess),"access",t+3600);
db.prepare("INSERT INTO oauth_requests VALUES(?,?,?,?)").run("r","s","c",t+120);
db.prepare("INSERT INTO oauth_codes VALUES(?,?,?)").run("c","c",t+120);
db.prepare("INSERT INTO probe_job VALUES(1,?,?,?,?,?)").run("id","challenge","queued",null,t+120);
db.prepare("INSERT INTO mca_tool_session VALUES(1,?,?,?,?,?,?)").run("session","key","[]",t+120,0,9);
db.prepare("INSERT INTO mca_tool_job VALUES(1,?,?,?,?,?,?,?,?,?)").run("job","session","mobile_status","cipher","queued",null,t+120,hash(apiKey),null);
const binding={prepare(sql){const s=db.prepare(sql);const bind=(...a)=>({async first(){return s.get(...a)??null},async run(){return s.run(...a)},apply(){return {results:s.all(...a)}}});return {...bind(),bind};},
async batch(stmts){db.exec("BEGIN");try{const r=stmts.map(s=>s.apply());db.exec("COMMIT");return r;}catch(e){db.exec("ROLLBACK");throw e;}}};
const env={BASE:base,DB:binding,CLIENT_SECRET:newSecret,DEVICE_KEY:newKey};
async function req(w,path,token,body,method="POST"){
 const headers={...(token?{Authorization:"Bearer "+token}:{}),...(body!==undefined?{"Content-Type":"application/json"}:{})};
 return w.fetch(new Request(base+path,{method,headers,...(body!==undefined?{body:JSON.stringify(body)}:{})}),env);
}
const apiRecord=db.prepare("SELECT * FROM mcp_api_key").get(),policy=db.prepare("SELECT * FROM gateway_policy").get();
const proposed={previous:hash(oldPair),next:hash(newPair)};
assert.equal((await req(recovery,"/health",undefined,undefined,"GET")).status,200);
for(const path of ["/mcp","/mcp-key","/authorize","/token","/device/tools/start","/device/poll"]){
 assert.equal((await req(recovery,path,apiKey,{})).status,503);
}
assert.equal((await req(recovery,"/device/recovery/reset",oldKey,proposed)).status,401);
assert.equal((await req(recovery,"/device/recovery/reset",newKey,{...proposed,previous:hash("wrong")})).status,409);
assert.equal((await req(recovery,"/device/recovery/reset",newKey,{...proposed,other:true})).status,400);
assert.equal(db.prepare("SELECT hash FROM pairing").get().hash,hash(oldPair));
assert.equal((await(await req(recovery,"/device/recovery/status",newKey,{next:proposed.next})).json()).state,"locked");
assert.equal((await(await req(recovery,"/device/recovery/reset",newKey,proposed)).json()).state,"reset");
assert.equal(db.prepare("SELECT hash FROM pairing").get().hash,proposed.next);
assert.equal(db.prepare("SELECT used FROM pairing").get().used,0);
assert.deepEqual(db.prepare("SELECT * FROM mcp_api_key").get(),apiRecord);
const changed=db.prepare("SELECT * FROM gateway_policy").get();
assert.equal(changed.generation,policy.generation+1);assert.equal(changed.revision,policy.revision+1);
for(const k of ["pair_seconds","access_seconds","refresh_seconds","code_seconds","probe_enabled"])assert.equal(changed[k],policy[k]);
for(const table of ["oauth_requests","oauth_codes","oauth_tokens","probe_job","mca_tool_job","mca_tool_session"])
 assert.equal(db.prepare("SELECT count(*) AS n FROM "+table).get().n,0);
assert.equal((await(await req(recovery,"/device/recovery/reset",newKey,proposed)).json()).state,"reset");
assert.deepEqual(db.prepare("SELECT * FROM gateway_policy").get(),changed);
const rpc={jsonrpc:"2.0",id:1,method:"tools/list",params:{}};
assert.equal((await req(worker,"/device/poll",oldKey,{})).status,401);
assert.equal((await req(worker,"/mcp",oldAccess,rpc)).status,401);
assert.equal((await req(worker,"/device/recovery/status",newKey,{next:proposed.next})).status,404);
const list=await(await req(worker,"/mcp-key",apiKey,rpc)).json();
assert.equal(list.result.tools.length,30);
const probe=new URLSearchParams({client_id:"mca-owner",client_secret:oldSecret,grant_type:"mca_credential_probe"});
async function token(f){return worker.fetch(new Request(base+"/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:f.toString()}),env);}
assert.equal((await token(probe)).status,401);
probe.set("client_secret",newSecret);assert.equal((await token(probe)).status,400);
const cloud=await(await req(worker,"/device/tools/status",newKey,{})).json();assert.equal(cloud.active,false);
console.log("Recovery maintenance: owner-only, atomic CAS, idempotent reset, old access invalidated, API-key record and 30 tools preserved, disarmed.");
