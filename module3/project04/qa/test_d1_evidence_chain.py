"""Steps for features/d1_evidence_chain.feature. D1 code runs in a subprocess (cwd/PYTHONPATH = gate D1)."""
import json
import os
import subprocess
import sys
from pathlib import Path

from pytest_bdd import parsers, scenarios, then, when

D1 = Path(__file__).resolve().parents[1] / "project04_gate_d1"
HARNESS = Path(__file__).with_name("d1_harness.py")

scenarios("d1_evidence_chain.feature")


def probe(name, kind=None):
    args = [sys.executable, str(HARNESS), name] + ([kind] if kind else [])
    proc = subprocess.run(args, cwd=D1, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PYTHONPATH": str(D1)})
    assert proc.returncode == 0, proc.stderr[-500:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@when("the D1 manifest is built from the synthetic trace", target_fixture="result")
def build():
    return probe("build_verify")


@then(parsers.parse('it verifies with {count:d} events from sources "{sources}"'))
def verifies(result, count, sources):
    assert (result["verified"], result["events"], result["sources"]) == \
        (True, count, [s.strip() for s in sources.split(",")])


@then("it declares that not all sources are verified")
def not_all_verified(result):
    assert result["all_sources_verified"] is False


@when(parsers.parse('the stored manifest is tampered with to "{edit}"'), target_fixture="result")
def tamper(edit):
    return probe("tamper", edit)


@then("verification fails")
def fails(result):
    assert result["verified"] is False


@when(parsers.parse('the trace contains "{kind}"'), target_fixture="result")
def bad_input(kind):
    return probe("reject", kind)


@then("the manifest build is rejected")
def rejected(result):
    assert result["rejected"] is True


@when('the OPA denial is edited to "allow" and the chain is rebuilt', target_fixture="result")
def rewrite():
    return probe("gap_rewrite")


@then(parsers.parse('the rebuilt manifest verifies with the OPA outcome "{outcome}"'))
def rewrite_verifies(result, outcome):
    assert (result["verified"], result["opa_outcome"]) == (True, outcome)


@when("the last two records are dropped and only the metadata is updated", target_fixture="result")
def truncate():
    return probe("gap_truncate")


@then(parsers.parse("the truncated manifest verifies with {count:d} events"))
def truncate_verifies(result, count):
    assert (result["verified"], result["events"]) == (True, count)


@when("summaries containing credentials are redacted", target_fixture="result")
def redaction():
    return probe("gap_redaction")


@then(parsers.parse('the "{sample}" sample is redacted'))
def is_redacted(result, sample):
    assert result[sample] is True


@then(parsers.parse('the "{sample}" sample is not redacted'))
def not_redacted(result, sample):
    assert result[sample] is False


@when("every event in the trace claims source_verified", target_fixture="result")
def self_verified():
    return probe("gap_verified")


@then("the manifest declares all sources verified")
def declares_verified(result):
    assert (result["all_sources_verified"], result["verified"]) == (True, True)
