"""Steps for features/d2_signed_collection.feature. D2 code runs in a subprocess (cwd/PYTHONPATH = gate D2)."""
import json
import os
import subprocess
import sys
from pathlib import Path

from pytest_bdd import parsers, scenarios, then, when

D2 = Path(__file__).resolve().parents[1] / "project04_gate_d2"
HARNESS = Path(__file__).with_name("d2_harness.py")

scenarios("d2_signed_collection.feature")


def probe(name, kind=None):
    args = [sys.executable, str(HARNESS), name] + ([kind] if kind else [])
    proc = subprocess.run(args, cwd=D2, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONPATH": str(D2)})
    assert proc.returncode == 0, proc.stderr[-500:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@when("each layer's event is signed with its own key and collected", target_fixture="result")
def valid():
    return probe("valid")


@then(parsers.parse("{count:d} events are signature-verified with nothing quarantined"))
def verified_count(result, count):
    assert (result["verified_events"], result["quarantined"]) == (count, 0)


@then("the manifest declares all sources verified")
def all_verified(result):
    assert result["all_sources_verified"] is True


@then("the collection does not claim cloud origin or complete log delivery")
def no_cloud_claims(result):
    assert (result["claims"]["cloud_origin_proven"], result["claims"]["complete_log_delivery_proven"]) == (False, False)


@when(parsers.parse('the collector receives "{record}"'), target_fixture="result")
def receives(record):
    return probe("quarantine", record)


@then(parsers.parse("no event is signature-verified and {count:d} record is quarantined"))
def all_quarantined(result, count):
    assert (result["verified_events"], result["quarantined"]) == (0, count)


@then("the quarantine entry stores no raw record body")
def digest_only(result):
    assert result["stores_raw_body"] is False


@when("one signed event appears twice in a single collection", target_fixture="result")
def duplicate():
    return probe("duplicate_in_run")


@then(parsers.parse("{verified:d} event is signature-verified and {quarantined:d} record is quarantined"))
def split(result, verified, quarantined):
    assert (result["verified_events"], result["quarantined"]) == (verified, quarantined)


@when("one signed event is collected in two separate runs", target_fixture="result")
def replay():
    return probe("replay_across_runs")


@then("both runs report it as signature-verified")
def both_runs(result):
    assert (result["run1_verified"], result["run2_verified"]) == (1, 1)


@when('an authenticated collection is edited to turn the OPA denial into "allow" and rebuilt', target_fixture="result")
def forge():
    return probe("forge_verified_manifest")


@then("the forged manifest verifies and still declares all sources verified")
def forged(result):
    assert (result["verified"], result["all_sources_verified"], result["opa_outcome"]) == (True, True, "allow")


@when("a signed event is collected", target_fixture="result")
def receipt():
    return probe("receipt_fields")


@then("its receipt claims the signature was verified")
def claims_verified(result):
    assert result["signature_verified_claim"] is True


@then("the receipt does not contain the signature for independent re-verification")
def no_signature(result):
    assert result["has_signature"] is False
