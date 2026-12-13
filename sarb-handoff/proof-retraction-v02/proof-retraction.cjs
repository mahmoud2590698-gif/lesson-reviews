"use strict";
// Local prototype: explicit justification graph, no files, APIs, or publication.
const {createHash} = require("node:crypto");
const assert = require("node:assert/strict");
const digest = x => createHash("sha256").update(JSON.stringify(x)).digest("hex");
const uniq = xs => [...new Set(xs)];
const stable = xs => [...xs].sort();
const clone = x => JSON.parse(JSON.stringify(x));

class Graph {
  #nodes = new Map();
  #receipts = new Map();
  #serial = 0;
  #state = new Map();
  #seen = new Map();

  #put(n) {
    if (!n.id || this.#nodes.has(n.id)) throw Error("duplicate_or_missing_id");
    this.#nodes.set(n.id,n); this.#refresh();
  }
  evidence({id, kind, scope, origin, root, payload}) {
    for (const v of [kind,scope,origin,payload]) if(typeof v!=="string" || !v.trim()) throw Error("incomplete_evidence");
    const upstream = root == null ? null : this.#nodes.get(root);
    if (root != null && upstream?.type!=="evidence") throw Error("unknown_root");
    if (upstream && origin!==upstream.origin) throw Error("cannot_relabel_origin");
    this.#put({type:"evidence",id,kind,scope,origin,upstream:root??null,payloadHash:digest(payload),revoked:false});
  }
  decision({id,scope,proofs,requires=[],minOrigins=0,conflicts=[], action="record"}) {
    if (typeof scope!=="string" || !scope || !Array.isArray(proofs) || !proofs.length ||
         !Number.isInteger(minOrigins) || minOrigins<0 || !["record","propose"].includes(action))
      throw Error("malformed_decision");
    for (const p of proofs) {
      if(!Array.isArray(p)||!p.length||uniq(p).length!==p.length) throw Error("empty_or_duplicate_proof");
      for (const k of p) {
        const n=this.#nodes.get(k);
        if(!n) throw Error("missing_or_forward_dependency");
        if(n.type==="evidence" && n.scope!==scope) throw Error("scope_mismatch");
      }
    }
    for (const k of conflicts) {
      const n=this.#nodes.get(k);
      if(n?.type!=="evidence" || n.scope!==scope) throw Error("invalid_conflict");
    }
    this.#put({type:"decision",id,scope,proofs:proofs.map(stable),requires:uniq(requires),
      minOrigins,conflicts:uniq(conflicts),action,withdrawn:false});
  }
  #refresh() {
    const next=new Map();
    for (const [id,n] of this.#nodes) {
      if(n.type==="evidence"){
        const upstream=n.upstream?next.get(n.upstream):null;
        const live=!n.revoked && (!n.upstream||upstream?.status==="supported");
        next.set(id,{status:live?"supported":"unsupported",liveProofs:[],lineage:live?uniq([id,...(upstream?.lineage||[])]):[],scopedKinds:live?[n.kind]:[],fingerprint:digest([id,n.payloadHash,upstream?.fingerprint,live])});
      }
    }
    for (const [id,n] of this.#nodes) {
      if(n.type!=="decision")continue;
      const contradiction=n.conflicts.filter(k=>next.get(k).status==="supported");
      const trueProofs=[];
      for (const p of n.proofs) {
        if(!p.every(k=>next.get(k).status==="supported"))continue;
        const direct=p.map(k=>this.#nodes.get(k)).filter(x=>x.type==="evidence");
        // A different decision contributes lineage, never a new direct source kind.
        const kinds=uniq(direct.map(e=>e.kind));
        if(!n.requires.every(k=>kinds.includes(k)))continue;
        const origins=uniq(direct.map(e=>e.origin));
        if(origins.length<n.minOrigins)continue;
        trueProofs.push(p);
      }
      const status=n.withdrawn?"withdrawn":contradiction.length?"contested":trueProofs.length?"supported":"unsupported";
      const liveProofs=status==="supported"?trueProofs:[];
      const lineage=uniq(liveProofs.flatMap(p=>p.flatMap(k=>next.get(k).lineage)));
      const fingerprint=digest([id,status,liveProofs.map(p=>p.map(k=>[k,next.get(k).fingerprint])),stable(contradiction)]);
      // A return to the same fingerprint after invalidation is still a new epoch.
      const last=this.#seen.get(id);
      const epoch=last?.fingerprint===fingerprint?last.epoch:++this.#serial;
      this.#seen.set(id,{fingerprint,epoch});
      next.set(id,{status,liveProofs,lineage,contradiction,fingerprint,epoch});
    }
    this.#state=next;
  }
  challenge(id,evidenceId) {
    const n=this.#nodes.get(id),e=this.#nodes.get(evidenceId);
    if(n?.type!=="decision" || e?.type!=="evidence" || n.scope!==e.scope) throw Error("invalid_conflict");
    if(n.conflicts.includes(evidenceId))return [];
    const before=this.#state; n.conflicts.push(evidenceId); this.#refresh();
    return this.#impact(before);
  }
  #mutate(id,kind,note) {
    const n=this.#nodes.get(id);
    if(n?.type!==kind || typeof note!=="string" || !note.trim()) throw Error("invalid_withdrawal");
    if(n.revoked||n.withdrawn)return [];
    const before=this.#state; n[kind==="evidence"?"revoked":"withdrawn"]=true;
    n.withdrawalReason=note; this.#refresh();
    return this.#impact(before);
  }
  #impact(before) {
    return [...this.#nodes.values()].filter(m=>m.type==="decision").flatMap(m=>{
      const b=before.get(m.id),a=this.#state.get(m.id);
      if(a.fingerprint===b.fingerprint)return [];
      const item={id:m.id,from:b.status,to:a.status,
        consequence:a.status!=="supported"?"block_or_reassess":b.status==="supported"?"rebind_proof":"new_review_required"};
      if(this.#receipts.has(m.id))item.published_readbacks_needing_review=this.#receipts.get(m.id).map(x=>x.readback);
      return [item];
    });
  }
  revoke(id,note){return this.#mutate(id,"evidence",note);}
  withdraw(id,note){return this.#mutate(id,"decision",note);}
  status(id) {
    const s=this.#state.get(id);if(!s)throw Error("unknown_item");
    return clone(s);
  }
  proposeTicket(id,targetRevision) {
    const n=this.#nodes.get(id),s=this.status(id);
    if(n.action!=="propose"||s.status!=="supported"||!targetRevision)throw Error("proposal_blocked");
    return {id,targetRevision,proof:s.fingerprint,epoch:s.epoch};
  }
  assertTicket(t,currentRevision) {
    if(!t?.id)throw Error("invalid_ticket");
    const now=this.proposeTicket(t.id,currentRevision);
    if(t.targetRevision!==now.targetRevision||t.epoch!==now.epoch||t.proof!==now.proof)throw Error("stale_ticket");
    return true;
  }
  // Only records a simulated receipt after validation. Never publishes.
  certify(t,currentRevision,readbackHash){
    this.assertTicket(t,currentRevision);
    if(!readbackHash)throw Error("missing_readback");
    const ledger=this.#receipts.get(t.id)||[];
    if(ledger.some(r=>r.epoch===t.epoch&&r.targetRevision===currentRevision&&r.readback===readbackHash))return "idempotent";
    ledger.push({epoch:t.epoch,targetRevision:currentRevision,readback:readbackHash});
    this.#receipts.set(t.id,ledger);return "recorded";
  }
}

function tests() {
  const results={};
  const run=(name,f)=>{f();results[name]="pass";};
  const e=(g,id,kind,scope,origin="first",root)=>g.evidence({id,kind,scope,origin,root,payload:id});
  run("01_independent_alternative_survives",()=>{
    const g=new Graph(); e(g,"A","edition","quote");e(g,"B","edition","quote","second");
    g.decision({id:"D",scope:"quote",proofs:[["A"],["B"]],requires:["edition"],action:"propose"});
    const t=g.proposeTicket("D","rev1");
    assert.deepEqual(g.revoke("A","Edition match was withdrawn"),[{id:"D",from:"supported",to:"supported",consequence:"rebind_proof"}]);
    assert.deepEqual(g.status("D").lineage,["B"]);assert.throws(()=>g.assertTicket(t,"rev1"),/stale_ticket/);
  });
  run("02_chain_loses_only_affected_branch",()=>{
    const g=new Graph();e(g,"E","page","body");e(g,"clean","page","other");
    g.decision({id:"body",scope:"body",proofs:[["E"]]});
    g.decision({id:"card",scope:"card",proofs:[["body"]]});
    g.decision({id:"reel",scope:"reel",proofs:[["card"]]});
    g.decision({id:"unrelated",scope:"other",proofs:[["clean"]]});
    assert.deepEqual(g.revoke("E","Wrong snapshot").map(x=>x.id),["body","card","reel"]);
    assert.equal(g.status("unrelated").status,"supported");
  });
  run("03_three_echoes_are_not_three_sources",()=>{
    const g=new Graph();e(g,"A","edition","quote","same");
    for(const n of ["B","C","D"])e(g,n,"edition","quote","same","A");
    g.decision({id:"corroborated",scope:"quote",proofs:[["B","C","D"]],minOrigins:2});
    assert.equal(g.status("corroborated").status,"unsupported");
    assert.throws(()=>e(g,"fakeNew","edition","quote","renamed","A"),/cannot_relabel_origin/);
  });
  run("04_edition_support_does_not_satisfy_audio_gate",()=>{
    const g=new Graph();e(g,"edition","edition","L2532");e(g,"transcript","machine_transcript","L2532");
    g.decision({id:"published_word_differs_from_edition",scope:"L2532",proofs:[["edition"]],requires:["edition"]});
    g.decision({id:"replace_spoken_word",scope:"L2532",proofs:[["edition","transcript"]],requires:["heard_audio"],action:"propose"});
    assert.equal(g.status("published_word_differs_from_edition").status,"supported");
    assert.throws(()=>g.proposeTicket("replace_spoken_word","rev1"),/proposal_blocked/);
  });
  run("05_private_card_is_not_body_evidence",()=>{
    const g=new Graph();e(g,"E","page","L2702:hidden_card");
    assert.throws(()=>g.decision({id:"B",scope:"L2702:body",proofs:[["E"]]}),/scope_mismatch/);
  });
  run("06_counter_does_not_create_a_new_canonical_lesson",()=>{
    const g=new Graph();e(g,"count","counter","L1368");e(g,"redirect","redirect","L1368");
    g.decision({id:"duplicate_count_candidate",scope:"L1368",proofs:[["count"]],conflicts:["redirect"],action:"propose"});
    g.decision({id:"alias_L1368_to_L2554",scope:"L1368",proofs:[["redirect"]],requires:["redirect"]});
    assert.equal(g.status("duplicate_count_candidate").status,"contested");
    assert.equal(g.status("alias_L1368_to_L2554").status,"supported");
    assert.throws(()=>g.proposeTicket("duplicate_count_candidate","rev"),/proposal_blocked/);
  });
  run("07_old_revision_cannot_replay",()=>{
    const g=new Graph();e(g,"E","page","verse");
    g.decision({id:"B",scope:"verse",proofs:[["E"]],action:"propose"});
    const t=g.proposeTicket("B","rev1");assert.throws(()=>g.assertTicket(t,"rev2"),/stale_ticket/);
    assert.throws(()=>g.certify(t,"rev1",""),/missing_readback/);
    assert.equal(g.certify(t,"rev1","live-r1"),"recorded");
    assert.equal(g.certify(t,"rev1","live-r1"),"idempotent");
    assert.deepEqual(g.revoke("E","Invalid context")[0].published_readbacks_needing_review,["live-r1"]);
    assert.throws(()=>g.certify(t,"rev1","live-r1"),/proposal_blocked/);
  });
  run("08_forward_or_empty_proof_fails_closed",()=>{
    const g=new Graph();
    assert.throws(()=>g.decision({id:"D",scope:"x",proofs:[["D"]]}),/missing_or_forward_dependency/);
    assert.throws(()=>g.decision({id:"D",scope:"x",proofs:[[]]}),/empty_or_duplicate_proof/);
  });
  run("09_derivatives_lose_foundation_together",()=>{
    const g=new Graph();e(g,"source","edition","x");e(g,"echo","edition","x","first","source");
    g.decision({id:"rule",scope:"x",proofs:[["echo"]]});
    g.decision({id:"instance",scope:"x",proofs:[["rule"]],action:"propose"});
    assert.deepEqual(g.revoke("source","Provenance mismatch").map(r=>r.id),["rule","instance"]);
    assert.deepEqual(g.revoke("source","Repeated notification"),[]);
  });
  run("10_rule_rollback_does_not_kill_local_proof",()=>{
    const g=new Graph();e(g,"E","edition","x");e(g,"local","page","x","local");
    g.decision({id:"pattern",scope:"x",proofs:[["E"]]});
    g.decision({id:"instance",scope:"x",proofs:[["pattern"],["local"]],action:"propose"});
    g.decision({id:"patternOnly",scope:"x",proofs:[["pattern"]],action:"propose"});
    const changed=g.withdraw("pattern","False promotion");
    assert.deepEqual(changed.map(r=>[r.id,r.to]),[["pattern","withdrawn"],["instance","supported"],["patternOnly","unsupported"]]);
    assert.deepEqual(g.status("instance").lineage,["local"]);
  });
  run("11_unrelated_change_does_not_expire_ticket",()=>{
    const g=new Graph();e(g,"E","page","x");
    g.decision({id:"D",scope:"x",proofs:[["E"]],action:"propose"});
    const t=g.proposeTicket("D","rev");
    e(g,"Z","page","other"); g.revoke("Z","No longer available");
    assert.equal(g.assertTicket(t,"rev"),true);
  });
  run("12_decision_cannot_launder_source_kind",()=>{
    const g=new Graph();e(g,"E","machine_transcript","audio");
    g.decision({id:"prior_claim",scope:"audio",proofs:[["E"]]});
    g.decision({id:"edit",scope:"audio",proofs:[["prior_claim"]],requires:["heard_audio"],action:"propose"});
    assert.equal(g.status("edit").status,"unsupported");
  });
  run("13_late_counterevidence_blocks_a_prepared_action",()=>{
    const g=new Graph();e(g,"E","page","x");
    g.decision({id:"D",scope:"x",proofs:[["E"]],action:"propose"});
    g.decision({id:"child",scope:"card",proofs:[["D"]]});
    const t=g.proposeTicket("D","rev");
    e(g,"challenge","page","x","other");
    assert.deepEqual(g.challenge("D","challenge").map(r=>[r.id,r.to]),[["D","contested"],["child","unsupported"]]);
    assert.throws(()=>g.assertTicket(t,"rev"),/proposal_blocked/);
    g.revoke("challenge","Opposing snippet was itself invalid");
    assert.equal(g.status("D").status,"supported");
    assert.throws(()=>g.assertTicket(t,"rev"),/stale_ticket/);
    assert.equal(g.assertTicket(g.proposeTicket("D","rev"),"rev"),true);
  });
  let storm;
  run("14_compare_invalidation_strategies_against_oracle",()=>{
    const g=new Graph();e(g,"E","page","x");e(g,"E2","page","x","other");e(g,"Z","page","y");
    g.decision({id:"loses_only_proof",scope:"x",proofs:[["E"]]});
    g.decision({id:"keeps_alternative",scope:"x",proofs:[["E"],["E2"]]});
    g.decision({id:"unrelated",scope:"y",proofs:[["Z"]]});
    const ids=["loses_only_proof","keeps_alternative","unrelated"];
    const oracle=[false,true,true];
    g.revoke("E","Fabricated scenario: attribution refuted");
    const score=actual=>({
      unsafe_kept:actual.filter((v,i)=>v&&!oracle[i]).length,
      needless_holds:actual.filter((v,i)=>!v&&oracle[i]).length
    });
    storm={flat_keep_all:score([true,true,true]),global_freeze:score([false,false,false]),
      justification_graph:score(ids.map(id=>g.status(id).status==="supported"))};
    assert.deepEqual(storm.justification_graph,{unsafe_kept:0,needless_holds:0});
  });
  return {prototype:"sarb-proof-retraction-v0.2", tests:results,
    passed:Object.keys(results).length, controlled_comparison:storm, production_mutations:0, independent_agents_tested:0};
}
if (require.main===module) console.log(JSON.stringify(tests(),null,2));
module.exports={Graph,tests};
