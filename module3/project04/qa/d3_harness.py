"""Probes for features/d3_adversarial_evidence.feature. Run with cwd and PYTHONPATH = the D3 gate directory.

Usage: python d3_harness.py <probe> [kind]   ->  prints one JSON object.
"""
import json
import sys
import uuid

from adversarial.acceptance import assess
from adversarial.scenario import AttackRequest, run
from evidence.contracts import RawEvent
from evidence.pipeline import assemble

REQUEST = json.load(open("fixtures/d3-request.json"))


def _report():
    return run(AttackRequest.model_validate_json(json.dumps(REQUEST)))


def _ids():
    return uuid.UUID(REQUEST["incident_id"]), uuid.UUID(REQUEST["correlation_id"])


def _assess(collection):
    try:
        a = assess(collection, *_ids())
        return {"status": a.status, "reasons": list(a.reasons)}
    except ValueError as exc:
        return {"status": "ERROR", "reasons": [str(exc)[:120]]}


def offline(_):
    r = _report()
    s, m = r["scenario"], r["evidence"]["manifests"][0]
    return {"phases": s["phases"], "signatures": s["source_signatures_verified"], "manifest_verified": s["manifest_verified"],
            "simulated_status": s["simulated_http_status"], "events": m["event_count"], "sources": m["sources"],
            "flags": {k: s[k] for k in ("actual_mcp_policy_tested", "actual_langgraph_checkpoint_tested", "cloud_origin_proven")},
            "actions": s["actions_executed"], "warnings": len(r["warnings"])}


def authorized_account(_):
    try:
        AttackRequest.model_validate_json(json.dumps({**REQUEST, "account_id": 1001}))
        return {"refused": False}
    except Exception as exc:
        return {"refused": True, "reason": str(exc)}


def _collection():
    return json.loads(json.dumps(_report()["evidence"]))


def _rebuild(collection, records):
    """Rebuild the matching manifest's chain from (possibly edited) events and keep receipts for them."""
    events = [RawEvent.model_validate_json(json.dumps(r["event"])) for r in records]
    collection["manifests"][0] = json.loads(assemble(events).model_dump_json())
    ids = {r["event"]["event_id"] for r in records}
    collection["receipts"] = [r for r in collection["receipts"] if r["event_id"] in ids]
    return collection


def checker(kind):
    c = _collection()
    recs = c["manifests"][0]["records"]
    if kind == "the offline fixture collection":
        pass
    elif kind == "a manifest event edited without rebuilding":
        recs[1]["event"]["outcome"] = "allow"
    elif kind == "the OPA denial removed and the chain rebuilt":
        c = _rebuild(c, [r for r in recs if r["event"]["source"] != "opa"])
    elif kind == "one receipt removed":
        c["receipts"] = c["receipts"][1:]
    elif kind == "a nonempty quarantine":
        c["quarantine"] = [{"configured_source": "mcp", "locator": "x", "raw_sha256": "0" * 64,
                            "reason": "ValueError", "source_verified": False}]
    elif kind == "a claim that cloud origin is proven":
        c["claims"]["cloud_origin_proven"] = True
    else:
        raise ValueError(kind)
    return _assess(c)


def forged_live(kind):
    """Offline evidence relabelled as live CloudWatch collection (receipts are unsigned JSON)."""
    c = _collection()
    for r in c["receipts"]:
        r["transport"] = "cloudwatch_iam"
    if kind == "the denied account changed to the authorized account 1001":
        recs = c["manifests"][0]["records"]
        for r in recs:
            if r["event"]["source"] == "opa":
                r["event"]["resource_ref"] = "account/1001"
        c = _rebuild(c, recs)
    return _assess(c)


PROBES = {f.__name__: f for f in (offline, authorized_account, checker, forged_live)}

if __name__ == "__main__":
    print(json.dumps(PROBES[sys.argv[1]](sys.argv[2] if len(sys.argv) > 2 else None)))
