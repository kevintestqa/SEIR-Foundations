"""Probes for features/d2_signed_collection.feature. Run with cwd and PYTHONPATH = the D2 gate directory.

Keys are generated in memory per run (nothing written to disk). Usage: python d2_harness.py <probe> [kind]
"""
import base64
import json
import sys
import uuid

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from collectors.ingest import ingest_lines, safe_output
from evidence.contracts import Outcome
from evidence.pipeline import assemble, load_jsonl, verify
from evidence.provenance import TrustRegistry, sign_demo

EVENTS = {e.source.value: e for e in load_jsonl(open("fixtures/synthetic_trace.jsonl").read())}
KEYS = {s: Ed25519PrivateKey.generate() for s in EVENTS}


def registry():
    return TrustRegistry.from_config({"keys": [
        {"key_id": f"{s}.lab", "source": s,
         "public_key_b64": base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()}
        for s, k in KEYS.items()]})


def envelope(source, *, key_source=None, event=None):
    key_source = key_source or source
    return sign_demo(event or EVENTS[source], f"{key_source}.lab", KEYS[key_source])


def line(env):
    return env.model_dump_json()


def collect(entries):
    return safe_output(ingest_lines(entries, registry()))


def valid(_):
    out = collect([(s, f"local/{s}", line(envelope(s))) for s in EVENTS])
    m = out["manifests"][0]
    return {"verified_events": out["claims"]["signature_verified_count"], "quarantined": len(out["quarantine"]),
            "all_sources_verified": m["all_sources_verified"], "claims": out["claims"]}


def quarantine(kind):
    if kind == "summary edited after signing":
        data = json.loads(line(envelope("jwt"))); data["event"]["summary"] = "edited after signing"
        entry = ("jwt", "local/1", json.dumps(data))
    elif kind == "the JWT key signing an OPA event":
        env = envelope("opa", key_source="jwt")
        data = json.loads(line(env)); data["source"] = "opa"; data["key_id"] = "jwt.lab"
        entry = ("opa", "local/1", json.dumps(data))
    elif kind == "envelope source differing from event source":
        data = json.loads(line(envelope("jwt"))); data["event"]["source"] = "opa"
        entry = ("jwt", "local/1", json.dumps(data))
    elif kind == "an unknown key ID":
        data = json.loads(line(envelope("jwt"))); data["key_id"] = "jwt.rogue"
        entry = ("jwt", "local/1", json.dumps(data))
    elif kind == "a record from the wrong log group":
        entry = ("opa", "local/1", line(envelope("jwt")))
    elif kind == "a garbage signature":
        data = json.loads(line(envelope("jwt"))); data["signature_b64"] = "A" * 88
        entry = ("jwt", "local/1", json.dumps(data))
    elif kind == "an unsigned B3 proxy audit line":
        entry = ("mcp", "b3/proxy/1", json.dumps({"component": "mcp_auth_proxy", "correlation_id": str(uuid.uuid4()),
                 "subject_present": True, "method": "initialize", "outcome": "allow", "reason_code": "OK", "duration_ms": 133}))
    elif kind == "an event pre-marked source_verified":
        data = json.loads(line(envelope("jwt"))); data["event"]["source_verified"] = True
        entry = ("jwt", "local/1", json.dumps(data))
    else:
        raise ValueError(kind)
    out = collect([entry])
    q = out["quarantine"]
    return {"verified_events": out["claims"]["signature_verified_count"], "quarantined": len(q),
            "stores_raw_body": any(set(x) - {"configured_source", "locator", "raw_sha256", "reason", "source_verified"} for x in q)}


def duplicate_in_run(_):
    env = line(envelope("jwt"))
    out = collect([("jwt", "local/1", env), ("jwt", "local/2", env)])
    return {"verified_events": out["claims"]["signature_verified_count"], "quarantined": len(out["quarantine"])}


def replay_across_runs(_):
    env = line(envelope("jwt"))
    first, second = collect([("jwt", "run1/1", env)]), collect([("jwt", "run2/1", env)])
    return {"run1_verified": first["claims"]["signature_verified_count"],
            "run2_verified": second["claims"]["signature_verified_count"]}


def forge_verified_manifest(_):
    """Take an authenticated collection, flip the OPA outcome, rebuild the chain from the verified events."""
    out = ingest_lines([(s, f"local/{s}", line(envelope(s))) for s in EVENTS], registry())
    events = [r.event for r in out.manifests[0].records]
    forged = [e.model_copy(update={"outcome": Outcome.ALLOW}) if e.source.value == "opa" else e for e in events]
    m = assemble(forged)
    return {"verified": verify(m), "all_sources_verified": m.all_sources_verified,
            "opa_outcome": next(r.event.outcome.value for r in m.records if r.event.source.value == "opa")}


def receipt_fields(_):
    out = collect([("jwt", "local/1", line(envelope("jwt")))])
    receipt = out["receipts"][0]
    return {"fields": sorted(receipt), "has_signature": any("signature_b64" == k for k in receipt),
            "signature_verified_claim": receipt["signature_verified"]}


PROBES = {f.__name__: f for f in (valid, quarantine, duplicate_in_run, replay_across_runs,
                                  forge_verified_manifest, receipt_fields)}

if __name__ == "__main__":
    print(json.dumps(PROBES[sys.argv[1]](sys.argv[2] if len(sys.argv) > 2 else None)))
