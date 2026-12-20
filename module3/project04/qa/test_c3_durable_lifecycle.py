"""Steps for features/c3_durable_lifecycle.feature. C3 code always runs in a subprocess (cwd = gate C3)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

C3 = Path(__file__).resolve().parents[1] / "project04_gate_c3"
HARNESS = Path(__file__).with_name("c3_harness.py")
INCIDENT = json.loads((C3 / "fixtures" / "incident.json").read_text())["incident_id"]

scenarios("c3_durable_lifecycle.feature")


@pytest.fixture
def ctx():
    return {}


def _cli(ctx, *args):
    proc = subprocess.run([sys.executable, "-m", "workflows.cli", "--db", str(ctx["db"]), *args],
                          cwd=C3, capture_output=True, text=True, timeout=120)
    ctx["last"] = proc
    return proc


def _status(ctx, incident=INCIDENT):
    proc = _cli(ctx, "inspect", "--incident-id", incident)
    assert proc.returncode == 0, proc.stderr[-300:]
    return json.loads(proc.stdout)


@given("a fresh C3 checkpoint database")
def fresh_db(ctx, tmp_path):
    ctx["db"] = tmp_path / "c3.sqlite"


@when("the CLI starts the fixture incident")
@given("the CLI has started the fixture incident")
def start(ctx):
    proc = _cli(ctx, "start", "--event", "fixtures/incident.json")
    assert proc.returncode == 0, proc.stderr[-300:]
    ctx["state"] = json.loads(proc.stdout)


@then(parsers.parse('the case status is "{status}" with pending node "{node}"'))
def status_pending(ctx, status, node):
    assert (ctx["state"]["status"], ctx["state"]["pending_nodes"]) == (status, [node])


@then(parsers.parse('the case status is "{status}" with no pending node'))
def status_terminal(ctx, status):
    assert (ctx["state"]["status"], ctx["state"]["pending_nodes"]) == (status, [])


@then(parsers.parse('a new CLI process inspecting the case sees status "{status}"'))
def inspect_fresh(ctx, status):
    assert _status(ctx)["status"] == status


@then("no actions were executed")
def no_actions(ctx):
    assert ctx["state"]["actions_executed"] == []


@when(parsers.parse('a new CLI process resumes it with a rejection by reviewer "{reviewer}"'))
def reject(ctx, reviewer):
    proc = _cli(ctx, "resume", "--incident-id", INCIDENT, "--reject", "--reviewer", reviewer,
                "--rationale", "Additional evidence is needed")
    assert proc.returncode == 0, proc.stderr[-300:]
    ctx["state"] = json.loads(proc.stdout)


@then(parsers.parse('resuming the closed case again is refused with "{message}"'))
def resume_closed(ctx, message):
    proc = _cli(ctx, "resume", "--incident-id", INCIDENT, "--approve", "--reviewer", "instructor",
                "--rationale", "Trying to flip the outcome")
    assert proc.returncode != 0 and message in (proc.stderr + proc.stdout)


@when(parsers.parse('the CLI is asked to "{operation}"'))
def unsafe_operation(ctx, operation):
    if operation == "start the same incident again":
        _cli(ctx, "start", "--event", "fixtures/incident.json")
    elif operation == 'resume with reviewer "x"':
        _cli(ctx, "resume", "--incident-id", INCIDENT, "--reject", "--reviewer", "x",
             "--rationale", "Additional evidence is needed")
    elif operation == "inspect an unknown incident":
        _cli(ctx, "inspect", "--incident-id", "00000000-0000-4000-8000-000000000000")
    else:
        raise ValueError(operation)


@then(parsers.parse('it is refused with "{message}"'))
def refused(ctx, message):
    assert ctx["last"].returncode != 0 and message in (ctx["last"].stderr + ctx["last"].stdout)


@then(parsers.parse('the case status is still "{status}"'))
def still(ctx, status):
    assert _status(ctx)["status"] == status


@when(parsers.parse('the graph probe "{probe}" runs'), target_fixture="probe")
def graph_probe(probe):
    # A script run by path gets its own directory on sys.path, not cwd; put C3 there explicitly.
    proc = subprocess.run([sys.executable, str(HARNESS), probe], cwd=C3, capture_output=True, text=True,
                          timeout=120, env={**os.environ, "PYTHONPATH": str(C3)})
    assert proc.returncode == 0, proc.stderr[-500:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@then(parsers.parse('the probe raised "{error}"'))
def probe_raised(probe, error):
    assert probe["error"] == error


@then(parsers.parse('the probe status is "{status}" with pending node "{node}"'))
def probe_pending(probe, status, node):
    assert (probe["status"], probe["pending"]) == (status, [node])


@then(parsers.parse('the probe status is "{status}" with no pending node'))
def probe_terminal(probe, status):
    assert (probe["status"], probe["pending"]) == (status, [])


@then(parsers.parse("the probe's first status was \"{status}\""))
def probe_first(probe, status):
    assert probe["first"]["status"] == status


@then("the case was never reviewed")
def never_reviewed(probe):
    assert probe["reviewed"] is False


@then("the stored incident ID differs from the thread ID")
def mismatch(probe):
    assert probe["event_incident_id"] != probe["thread"]
