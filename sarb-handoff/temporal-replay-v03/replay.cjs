"use strict";
// Offline temporal replay. No website, network, Git, or publishing side effects.
const {Graph}=require("../proof-retraction-v02/proof-retraction.cjs");
const {readFileSync,writeFileSync,mkdtempSync,renameSync,rmSync}=require("node:fs");
const {join}=require("node:path");
const {tmpdir}=require("node:os");
const {createHash}=require("node:crypto");
const {spawnSync}=require("node:child_process");
const assert=require("node:assert/strict");
const read=p=>JSON.parse(readFileSync(p,"utf8"));
const write=(p,obj)=>{writeFileSync(p+".new",JSON.stringify(obj,null,2)+"\n");renameSync(p+".new",p)};
const hash=o=>createHash("sha256").update(JSON.stringify(o)).digest("hex");
const norm=s=>s.replace(/[\u064b-\u065f\u0670\u06d6-\u06edـ]/g,"").replace(/ٱ/g,"ا");
const rules={
 tur:["L438","body",o=>one(o,"[الطور: 25]","[الصافات: 27]")],
 mercy:["L438","body",o=>one(o,"فيرجون رحمة الله","فيرجون رحمه الله")],
 prayer:["L438","body",o=>one(o,"أكرمنا وأعطنا","أكرمنا وأعطينا")],
 conditional:["L436","body",o=>Array.isArray(o)&&o.length===3&&o.every(s=>norm(s).includes("برهن ربه﴾")&&norm(s).includes("يوسف: 24"))?"cancel_stale":"pending_recheck"],
 reading:["L437","body",o=>typeof o==="string"&&o.includes("تُعَلِّمُونَ")&&/والقراءة الأخرى[^﴿]*﴿[^﴾]*تَعْلَمُونَ/u.test(o)?"cancel_stale":"pending_recheck"],
 interpretation:["L436","excerpt",o=>typeof o==="string"&&o.trimStart().startsWith("فهذا هو برهان الله")?"fresh_editorial_review":"pending_recheck"],
 excerpt:["L2533","excerpt",o=>one(o,"فأنت على الحق وهم على الباطل","فأنت الحق وهم على الباطل")],
 body:["L2533","body",o=>typeof o==="string"&&o.includes("فأنت على الحق وهم على الباطل")?"keep": "pending_recheck"],
 hadith:["L2533","body",(o,n)=>typeof o==="string"&&o.includes("وأصل الحديث في البخاري")&&o.includes("إذا قضى")&&typeof n==="string"&&n.includes("الزيادة إذا قضى ليست في هذه الرواية")?"hold_audio":"pending_recheck"]
};
function one(o,good,bad){
 if(typeof o!=="string")return "pending_recheck";
 const a=norm(o).includes(good),b=norm(o).includes(bad);
 return a&&!b?"cancel_stale":b&&!a?"fresh_editorial_review":"pending_recheck";
}
function loadFirst(old){
 if(old.schema!==1||!old.observations)throw Error("invalid_archive_schema");
 const g=new Graph(), tickets={};
 for(const [id,v] of Object.entries(old.observations)){
  if(!v.report||!v.git_blob||!v.observation||!["candidate","keep","hold"].includes(v.intake))throw Error("invalid_archive_row");
  const scope=v.lesson+":"+v.layer+":"+id;
  g.evidence({id:"old:"+id,kind:"archive",scope,origin:"archive:"+v.git_blob,payload:v.observation});
  g.decision({id:"plan:"+id,scope,proofs:[["old:"+id]],requires:["archive"],action:v.intake==="candidate"?"propose":"record"});
  if(v.intake==="candidate")tickets[id]=g.proposeTicket("plan:"+id,"archive:"+v.git_blob);
 }
 return {g,tickets};
}
function snapshotBinding(checkpoint){
 return hash([checkpoint.archive,checkpoint.tickets]);
}
function capture(oldPath,checkpointPath){
 const old=read(oldPath), {tickets}=loadFirst(old);
 const checkpoint={archive:old,tickets};
 checkpoint.binding=snapshotBinding(checkpoint);
 write(checkpointPath,checkpoint);
}
function resume(checkpointPath,newPath,outPath){
 const checkpoint=read(checkpointPath);
 if(snapshotBinding(checkpoint)!==checkpoint.binding)throw Error("checkpoint_integrity");
 const late=read(newPath),{g,tickets}=loadFirst(checkpoint.archive);
 assert.deepEqual(tickets,checkpoint.tickets);
 const outcomes={};
 for(const [id,row] of Object.entries(checkpoint.archive.observations)) {
  const fresh=late.observations[id],rule=rules[id],t=tickets[id];
  const result=fresh&&rule&&fresh.lesson===row.lesson&&fresh.lesson===rule[0]&&fresh.layer===row.layer&&fresh.layer===rule[1]&&/^[a-f0-9]{64}$/.test(fresh.document_sha256)
   ? rule[2](fresh.observed,fresh.note_separate) : "pending_recheck";
  if(t) {
   // Archive evidence sustains only an old-version plan, not permission now.
   const current= fresh?.document_sha256?"live:"+fresh.document_sha256:"no_verified_current_version";
   assert.throws(()=>g.assertTicket(t,current),/stale_ticket/);
   if(result==="cancel_stale"){
    const scope=row.lesson+":"+row.layer+":"+id;
    g.evidence({id:"late:"+id,kind:"current_observation",scope,origin:fresh.url,payload:JSON.stringify(fresh.observed)});
    g.challenge("plan:"+id,"late:"+id);
    assert.equal(g.status("plan:"+id).status,"contested");
   }
  }
  outcomes[id]={lesson:row.lesson,layer:row.layer,old_plan:row.intake,result,
    archived_ticket_reused:false,publish:false,
    ...(fresh?.url?{live_source:fresh.url,document_sha256:fresh.document_sha256}:{})};
 }
 const tally={};
 for(const val of Object.values(outcomes))tally[val.result]=(tally[val.result]||0)+1;
 write(outPath,{capture_utc:late.capture_utc,outcomes,tally,website_writes:0,
  state_handoff:"checkpoint_file_only",editorial_agents_evaluated:0});
}
function selftest(){
 const a=__dirname, work=mkdtempSync(join(tmpdir(),"sarb-temporal-"));
 const at=f=>join(work,f), from=f=>join(a,f);
 function child(...args){
  return spawnSync(process.execPath,[__filename,...args],{encoding:"utf8",timeout:7000});
 }
 const must=(x)=>{if(x.status!==0)throw Error(x.stderr||String(x.error));};
 try{
  must(child("capture",from("archive.json"),at("checkpoint.json")));
  must(child("resume",at("checkpoint.json"),from("live.json"),at("result.json")));
  const result=read(at("result.json"));
  assert.deepEqual(result.tally,{cancel_stale:5,fresh_editorial_review:2,keep:1,hold_audio:1});
  const late=read(from("live.json"));delete late.observations.tur;
  late.observations.excerpt.layer="body";
  write(at("bad-live.json"),late);
  must(child("resume",at("checkpoint.json"),at("bad-live.json"),at("bad-result.json")));
  const bad=read(at("bad-result.json"));
  assert.equal(bad.outcomes.tur.result,"pending_recheck");
  assert.equal(bad.outcomes.excerpt.result,"pending_recheck");
  const tampered=read(at("checkpoint.json"));tampered.archive.observations.tur.intake="keep";
  write(at("tampered.json"),tampered);
  const reject=child("resume",at("tampered.json"),from("live.json"),at("should-not-exist.json"));
  assert.notEqual(reject.status,0);assert.match(reject.stderr,/checkpoint_integrity/);
  result.controls={missing_live_observation:"pending_recheck",wrong_layer:"pending_recheck",changed_checkpoint:"rejected",
    candidate_replay_on_new_revision:"rejected for every archived ticket"};
  return result;
 } finally {rmSync(work,{recursive:true,force:true});}
}
const [cmd,a,b,c]=process.argv.slice(2);
if(cmd==="capture")capture(a,b);
else if(cmd==="resume")resume(a,b,c);
else if(cmd==="selftest")console.log(JSON.stringify(selftest(),null,2));
else throw Error("usage: replay.cjs selftest | capture archive checkpoint | resume checkpoint later output");
