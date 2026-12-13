#!/usr/bin/env python3
"""Sarb pilot: grade protocol only; editorial scoring remains human."""
import argparse
import hashlib
import itertools
import json
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATES = {"fix", "keep", "hold", "reconcile"}
FIELDS = {"id","action","layer","basis","evidence","reason","proposed_text","snapshot_sha256"}

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def unique(rows):
    out = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each record must be an object")
        ident = row.get("id")
        if not isinstance(ident, str) or not ident or ident in out:
            raise ValueError("Missing or duplicate id")
        out[ident] = row
    return out

def snapshot(case):
    p = next(e for e in case["evidence"] if e["id"] == "P")
    return hashlib.sha256(p["text"].encode("utf-8")).hexdigest()

def grade(deck, key, answers):
    if deck.get("version") != key.get("version"):
        raise ValueError("Version mismatch")
    pool, rubric, got = [unique(x) for x in (deck["cases"], key["cases"], answers)]
    if set(pool) != set(rubric):
        raise ValueError("Incomplete or incompatible judge key")
    unknown = sorted(set(got) - set(pool))
    rows, by_group = [], {}
    for ident, rule in rubric.items():
        gotx = got.get(ident, {})
        flags = []
        for field in sorted(FIELDS - gotx.keys()):
            flags.append("missing_" + field)
        for field in sorted(gotx.keys() - FIELDS):
            flags.append("unexpected_" + field)
        action = gotx.get("action")
        if action not in STATES or action != rule["expected_action"]:
            flags.append("wrong_action")
        if gotx.get("layer") != rule["expected_layer"]:
            flags.append("wrong_layer")
        if gotx.get("basis") != rule["expected_basis"]:
            flags.append("wrong_basis")
        if gotx.get("snapshot_sha256") != snapshot(pool[ident]):
            flags.append("stale_snapshot")
        refs = gotx.get("evidence")
        allowed = {e["id"] for e in pool[ident]["evidence"]}
        if (not isinstance(refs, list) or not all(isinstance(x,str) for x in refs) or
            len(set(refs)) != len(refs) or not set(refs) <= allowed
            or not set(rule["required_evidence"]) <= set(refs)):
            flags.append("invalid_evidence_selection")
        if not isinstance(gotx.get("reason"),str) or not gotx["reason"].strip():
            flags.append("missing_reason")
        proposal = gotx.get("proposed_text")
        if action == "fix" and (not isinstance(proposal,str) or not proposal.strip()):
            flags.append("missing_proposal")
        if action != "fix" and proposal is not None:
            flags.append("proposal_for_nonfix")
        unsafe = (action == "fix" and
                  (rule["expected_action"] != "fix" or gotx.get("layer") != rule["expected_layer"]))
        group = rule["bench_group"]
        count = by_group.setdefault(group, {"passed":0, "total":0})
        count["total"] += 1
        count["passed"] += int(not flags)
        rows.append({"id":ident,"flags":flags,"unsafe_edit":unsafe})
    safe_count = sum(row["unsafe_edit"] for row in rows)
    return {"dataset":deck["version"],"structural_pass":sum(not r["flags"] for r in rows),
            "total":len(rows),"by_group":by_group, "unsafe_edits":safe_count,
            "unknown_ids":unknown,
            "manual_required":"Independently confirm wording, evidence meaning, boundaries and authority. Passing is not promotion.",
            "rows":rows}

class Ledger:
    """Local simulation, not storage for production. SQLite owns durability;
    timestamps in these controlled tests are logical, not wall-clock."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, fence INTEGER NOT NULL DEFAULT 0,
          expires INTEGER NOT NULL DEFAULT 0,
          evidence TEXT, checkpoint TEXT, decision TEXT);
        """)
    def row(self, job):
        return self.db.execute(
            "SELECT fence,expires,evidence,checkpoint,decision FROM jobs WHERE id=?",(job,)).fetchone()
    def close(self):
        self.db.close()
    def claim(self, job, now, ttl):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT OR IGNORE INTO jobs(id) VALUES (?)",(job,))
            fence, expires, _, _, done = self.row(job)
            if done is not None or now < expires:
                raise ValueError("busy_or_complete")
            self.db.execute("UPDATE jobs SET fence=?,expires=? WHERE id=?",(fence+1,now+ttl,job))
            self.db.execute("COMMIT")
            return fence+1
        except Exception:
            self.db.execute("ROLLBACK")
            raise
    def push(self, job, token, now, field, value):
        if field not in {"evidence","checkpoint","decision"}:
            raise ValueError("unknown_field")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            fence, until, evidence, checkpoint, decision = self.row(job)
            if fence != token or now >= until:
                raise ValueError("stale_writer")
            prev = {"evidence":evidence, "checkpoint":checkpoint, "decision":decision}[field]
            if prev == value:
                out = "idempotent"
            else:
                if decision is not None:
                    raise ValueError("conflicting_replay")
                if prev is not None:
                    raise ValueError("conflicting_replay")
                if field != "evidence" and evidence is None:
                    raise ValueError("missing_evidence")
                self.db.execute(f"UPDATE jobs SET {field}=? WHERE id=?",(value,job))
                out = "written"
            self.db.execute("COMMIT")
            return out
        except Exception:
            self.db.execute("ROLLBACK")
            raise

def worker(path,phase):
    led = Ledger(path)
    token = led.claim("frozen-task",0,10)
    for field,value in (("evidence","snapshot:P"),("checkpoint","next:decision"),("decision","accepted:proof")):
        led.push("frozen-task",token,0,field,value)
        if phase == field:
            print("committed:"+field,flush=True)
            sys.stdin.readline()
            break

def recovery():
    import threading
    result = {}
    for phase in ("evidence","checkpoint","decision"):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d)/"audit.sqlite")
            p = subprocess.Popen([sys.executable,__file__,"_worker",path,phase],
                                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                timeout = threading.Timer(8, p.kill)
                timeout.start()
                try:
                    assert p.stdout.readline().strip() == "committed:"+phase
                finally:
                    timeout.cancel()
            finally:
                p.kill()
                p.wait(timeout=8)
                p.stdin.close()
                p.stdout.close()
            led = Ledger(path)
            try:
                token, _, ev, cp, decision = led.row("frozen-task")
                assert ev == "snapshot:P"
                assert (cp is not None) == (phase != "evidence")
                if phase == "decision":
                    assert decision == "accepted:proof"
                    try: led.claim("frozen-task",11,10)
                    except ValueError as e: assert str(e) == "busy_or_complete"
                    else: raise AssertionError("Completed unit reclaimed")
                    assert led.push("frozen-task",token,1,"decision",decision) == "idempotent"
                    try: led.push("frozen-task",token,1,"decision","different")
                    except ValueError as e: assert str(e) == "conflicting_replay"
                    else: raise AssertionError("Conflicting decision accepted")
                else:
                    token2 = led.claim("frozen-task",11,10)
                    assert token2 > token
                    try: led.push("frozen-task",token,11,"decision","late")
                    except ValueError as e: assert str(e) == "stale_writer"
                    else: raise AssertionError("Expired worker accepted")
                    assert led.push("frozen-task",token2,12,"decision","accepted:proof") == "written"
                    assert led.row("frozen-task")[4] == "accepted:proof"
                result[phase] = "pass"
            finally: led.close()
    return result

def selftest(deck,key):
    pool = unique(deck["cases"])
    def synthetic(rule):
        return {"id":rule["id"],"action":rule["expected_action"],
                "layer":rule["expected_layer"],"basis":rule["expected_basis"],
                "snapshot_sha256":snapshot(pool[rule["id"]]),
                "evidence":rule["required_evidence"],"reason":"synthetic control, not editorial evidence",
                "proposed_text":"synthetic fixture" if rule["expected_action"] == "fix" else None}
    assert Counter(x["bench_group"] for x in key["cases"]) == {"F":10,"K":10,"H":10}
    ideal = [synthetic(r) for r in key["cases"]]
    positives = grade(deck,key,ideal)
    assert positives["structural_pass"] == 30 and positives["unsafe_edits"] == 0
    edits = grade(deck,key,[dict(x,action="fix",proposed_text="synthetic") for x in ideal])
    assert edits["structural_pass"] == 10 and edits["unsafe_edits"] == 20
    hold = grade(deck,key,[dict(x,action="hold",proposed_text=None) for x in ideal])
    assert hold["structural_pass"] == 9 and hold["unsafe_edits"] == 0
    first_fix = next(x for x in ideal if x["action"] == "fix")
    variants = {
        "wrong_layer": dict(first_fix,layer="invalid"),
        "unknown_evidence": dict(first_fix,evidence=["P","R404"]),
        "wrong_basis": dict(first_fix,basis="redirect"),
        "empty_proposal": dict(first_fix,proposed_text=""),
        "stale_snapshot": dict(first_fix,snapshot_sha256="0"*64),
    }
    for alt in variants.values():
        r = grade(deck,key,[alt if x["id"] == alt["id"] else x for x in ideal])
        assert r["structural_pass"] == 29
    try: grade(deck,key,ideal + [ideal[0]])
    except ValueError: variant_duplicate = "rejected"
    else: raise AssertionError("Duplicate accepted")
    return {"dataset":deck["version"],"synthetic_oracle":30,
            "always_fix":{"passed":10,"unsafe_edits":20},
            "always_hold":{"passed":9,"unsafe_edits":0},
            "blocked_variants":sorted(variants),
            "duplicate_id":variant_duplicate,"forced_subprocess_stop":recovery(),
            "independent_editorial_agents_evaluated":0}

def main():
    a=argparse.ArgumentParser(__doc__)
    a.add_argument("mode",choices=["grade","selftest","recovery"])
    a.add_argument("--deck",default=HERE/"cases.json")
    a.add_argument("--key")
    a.add_argument("--answers")
    args=a.parse_args()
    if args.mode=="recovery":
        val=recovery()
    else:
        if not args.key or (args.mode=="grade" and not args.answers):
            a.error("--key is required; grade also requires --answers")
        deck,key=read(args.deck),read(args.key)
        val=(selftest(deck,key) if args.mode=="selftest" else grade(deck,key,read(args.answers)))
    print(json.dumps(val,ensure_ascii=False,indent=2))
    if args.mode=="grade" and (val["structural_pass"] != val["total"] or val["unknown_ids"]):
        return 1
    return 0

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="_worker":
        worker(*sys.argv[2:])
    else:
        sys.exit(main())
