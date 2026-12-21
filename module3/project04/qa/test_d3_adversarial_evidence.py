"""Steps for features/d3_adversarial_evidence.feature. D3 code runs in a subprocess (cwd/PYTHONPATH = gate D3)."""
import json
import os
import subprocess
import sys
from pathlib import Path

from pytest_bdd import parsers, scenarios, then, when

D3 = Path(__file__).resolve().parents[1] / "project04_gate_d3"
HARNESS = Path(__file__).with_name("d3_harness.py")

scenarios("d3_adversarial_evidence.feature")


def probe(name, kind=None):
    args = [sys.executable, str(HARNESS), name] + ([kind] if kind else [])
    proc = subprocess.run(args, cwd=D3, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONPATH": str(D3)})
    assert proc.returncode == 0, proc.stderr[-500:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@when("the offline D3 scenario runs", target_fixture="result")
def offline():
    return probe("offline")


@then(parsers.parse('its phases are "{phases}"'))
def phases(result, phases):
    assert result["phases"] == [p.strip() for p in phases.split(",")]


@then(parsers.parse("{events:d} events from {sources:d} source types are signature-verified in a verified manifest"))
def signed(result, events, sources):
    assert (result["events"], len(result["sources"]), result["signatures"], result["manifest_verified"]) == \
        (events, sources, events, True)


@then("it reports a simulated 403, executes no actions and claims no live testing")
def honest(result):
    assert result["simulated_status"] == 403 and result["actions"] == []
    assert not any(result["flags"].values()) and result["warnings"] >= 1


@when("the scenario is asked to read the authorized account 1001", target_fixture="result")
def authorized():
    return probe("authorized_account")


@then("the request is refused")
def refused(result):
    assert result["refused"] is True and "unauthorized account" in result["reason"], result


@when(parsers.parse('the live checker assesses "{collection}"'), target_fixture="result")
def checker(collection):
    return probe("checker", collection)


@then(parsers.parse('the assessment fails with a reason containing "{reason}"'))
def fails(result, reason):
    assert result["status"] in ("FAIL", "ERROR") and any(reason in r for r in result["reasons"]), result


@when(parsers.parse('offline evidence is relabelled as live with "{change}"'), target_fixture="result")
def forged(change):
    return probe("forged_live", change)


@then("the live checker passes it")
def passes(result):
    assert result["status"] == "PASS", result
