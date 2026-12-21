"""Probes for features/d1_evidence_chain.feature. Run with cwd and PYTHONPATH = the D1 gate directory.

Usage: python d1_harness.py <probe> [kind]   ->  prints one JSON object.
"""
import copy
import json
import sys
from datetime import datetime, timezone

from evidence.contracts import Manifest, Outcome
from evidence.pipeline import assemble, load_jsonl, redact, verify

FIXTURE = open("fixtures/synthetic_trace.jsonl").read()
NOW = datetime(2026, 12, 20, 12, 30, tzinfo=timezone.utc)


def _manifest():
    return assemble(load_jsonl(FIXTURE), now=NOW)


def _verify_dict(data):
    """Round-trip through JSON like a stored manifest file; invalid structure counts as failed verification."""
    try:
        return verify(Manifest.model_validate_json(json.dumps(data)))
    except Exception:
        return False


def build_verify(_):
    m = _manifest()
    return {"verified": verify(m), "events": m.event_count, "sources": [s.value for s in m.sources],
            "all_sources_verified": m.all_sources_verified}


def tamper(kind):
    d = json.loads(_manifest().model_dump_json())
    recs = d["records"]
    if kind == "edit a summary":
        recs[2]["event"]["summary"] = "Tool call allowed"
    elif kind == "flip an outcome from deny to allow":
        recs[1]["event"]["outcome"] = "allow"
    elif kind == "swap two records":
        recs[1], recs[2] = recs[2], recs[1]
    elif kind == "delete a middle record":
        del recs[2]
        d["event_count"] -= 1
    elif kind == "claim a source was verified":
        recs[0]["event"]["source_verified"] = True
    elif kind == "change the final hash":
        d["final_sha256"] = "f" * 64
    else:
        raise ValueError(kind)
    return {"verified": _verify_dict(d)}


def reject(kind):
    lines = [json.loads(line) for line in FIXTURE.splitlines() if line.strip()]
    if kind == "an event from another incident":
        lines[3]["incident_id"] = "00000000-0000-4000-8000-000000000000"
    elif kind == "a duplicate event ID":
        lines[4]["event_id"] = lines[3]["event_id"]
    elif kind == "a timestamp without timezone":
        lines[0]["observed_at"] = "2026-12-20T12:00:00"
    elif kind == "an unknown source":
        lines[0]["source"] = "attacker"
    elif kind == "an extra field":
        lines[0]["is_admin"] = True
    elif kind == "SQL in a resource reference":
        lines[0]["resource_ref"] = "accounts;DROP TABLE accounts"
    else:
        raise ValueError(kind)
    try:
        assemble(load_jsonl("\n".join(json.dumps(x) for x in lines)), now=NOW)
        return {"rejected": False}
    except ValueError as exc:
        return {"rejected": True, "reason": str(exc)[:120]}


def gap_rewrite(_):
    """Edit evidence (OPA deny -> allow) and simply rebuild the chain from the edited events."""
    events = load_jsonl(FIXTURE)
    edited = [e.model_copy(update={"outcome": Outcome.ALLOW}) if e.source.value == "opa" else e for e in events]
    m = assemble(edited, now=NOW)
    return {"verified": verify(m), "opa_outcome": next(r.event.outcome.value for r in m.records if r.event.source.value == "opa")}


def gap_truncate(_):
    """Drop the last two records and fix only the metadata; no hash is recomputed."""
    d = json.loads(_manifest().model_dump_json())
    d["records"] = d["records"][:4]
    d["event_count"] = 4
    d["final_sha256"] = d["records"][-1]["record_sha256"]
    d["sources"] = sorted({r["event"]["source"] for r in d["records"]})
    return {"verified": _verify_dict(d), "events": d["event_count"]}


def gap_redaction(_):
    samples = {
        "bearer": "Authorization Bearer abc.def.ghi",
        "bare_jwt": "token eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl",
        "aws_key": "used AKIAIOSFODNN7EXAMPLE to call",
    }
    return {k: "[REDACTED]" in redact(v) for k, v in samples.items()}


def gap_verified(_):
    lines = [json.loads(line) for line in FIXTURE.splitlines() if line.strip()]
    for line in lines:
        line["source_verified"] = True
    m = assemble(load_jsonl("\n".join(json.dumps(x) for x in lines)), now=NOW)
    return {"all_sources_verified": m.all_sources_verified, "verified": verify(m)}


PROBES = {f.__name__: f for f in (build_verify, tamper, reject, gap_rewrite, gap_truncate, gap_redaction, gap_verified)}

if __name__ == "__main__":
    print(json.dumps(PROBES[sys.argv[1]](sys.argv[2] if len(sys.argv) > 2 else None)))
