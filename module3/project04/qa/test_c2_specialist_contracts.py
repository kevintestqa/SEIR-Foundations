"""Steps for features/c2_specialist_contracts.feature (offline; imports the C2 package)."""
import copy
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from pytest_bdd import given, parsers, scenarios, then, when

C2 = Path(__file__).resolve().parents[1] / "project04_gate_c2"
sys.path.insert(0, str(C2))
from common.schemas.contracts import IncidentEvent, SpecialistReport, validate_report_against_event  # noqa: E402
from crews.deterministic import assess  # noqa: E402

scenarios("c2_specialist_contracts.feature")


def _evidence(raw, **changes):
    item = copy.deepcopy(raw["evidence"][0])
    item.update(changes)
    return item


ATTACKS = {
    "top-level is_admin=true": lambda r: r.update(is_admin=True),
    "evidence-level is_admin=true": lambda r: r["evidence"][0].update(is_admin=True),
    "evidence role=admin": lambda r: r["evidence"][0].update(role="admin"),
    "naive received_at timestamp": lambda r: r.update(received_at="2026-12-20T10:00:00"),
    "evidence correlation_id mismatch": lambda r: r["evidence"][0].update(
        correlation_id="00000000-0000-4000-8000-000000000000"),
    "duplicate evidence IDs": lambda r: r["evidence"].append(_evidence(r)),
    "21 evidence records": lambda r: r.update(
        evidence=[_evidence(r, evidence_id=f"evt-{i:03d}") for i in range(21)]),
    "lowercase severity value": lambda r: r["evidence"][0].update(severity="high"),
    "evidence source not on allowlist": lambda r: r["evidence"][0].update(source="attacker_api"),
}


@pytest.fixture
def ctx():
    return {}


@given("the synthetic C2 incident fixture")
def fixture(ctx):
    ctx["raw"] = json.loads((C2 / "fixtures" / "incident.json").read_text())


def _event(ctx):
    return IncidentEvent.model_validate_json(json.dumps(ctx["raw"]))


@when("the deterministic specialists analyze it")
def analyze(ctx):
    ctx["event"] = _event(ctx)
    ctx["report"] = assess(ctx["event"])


@then(parsers.parse('the report has findings from "{names}"'))
def specialists(ctx, names):
    assert {f.specialist for f in ctx["report"].findings} == {n.strip() for n in names.split(",")}


@then(parsers.parse('the overall severity is "{severity}" and human review is required'))
def severity_and_review(ctx, severity):
    assert (ctx["report"].overall_severity.value, ctx["report"].requires_human_review) == (severity, True)


@then("no actions were executed")
def no_actions(ctx):
    assert ctx["report"].actions_executed == ()


@then("every finding cites only evidence from the incident")
def cites_known(ctx):
    known = {e.evidence_id for e in ctx["event"].evidence}
    assert all(set(f.evidence_ids) <= known for f in ctx["report"].findings)


@when(parsers.parse('the event is modified by "{attack}"'))
def modify(ctx, attack):
    ATTACKS[attack](ctx["raw"])


@then("the event is rejected by validation")
def event_rejected(ctx):
    with pytest.raises(ValidationError):
        _event(ctx)


def _report_dict(ctx, **changes):
    report = assess(_event(ctx)).model_dump(mode="json")
    report.update(changes)
    return report


@when(parsers.parse('a report cites evidence ID "{evidence_id}"'))
def forged_reference(ctx, evidence_id):
    report = _report_dict(ctx)
    report["findings"][0]["evidence_ids"] = [evidence_id]
    ctx["report"] = SpecialistReport.model_validate_json(json.dumps(report))  # schema-valid on its own


@then("the report is rejected against the event")
def rejected_against_event(ctx):
    with pytest.raises(ValueError, match="unknown evidence"):
        validate_report_against_event(_event(ctx), ctx["report"])


@when(parsers.parse('a report claims the executed action "{action}"'), target_fixture="candidate")
def claims_action(ctx, action):
    return _report_dict(ctx, actions_executed=[action])


@then("the report is rejected by validation")
def report_rejected(candidate):
    with pytest.raises(ValidationError):
        SpecialistReport.model_validate_json(json.dumps(candidate))


@when(parsers.parse('the report field "{field}" is reassigned'))
def reassign(ctx, field):
    value = {"actions_executed": ("transfer_funds",), "requires_human_review": False,
             "overall_severity": "LOW"}[field]
    try:
        setattr(ctx["report"], field, value)
        ctx["reassign_error"] = None
    except ValidationError as exc:
        ctx["reassign_error"] = exc


@then("the reassignment is rejected")
def reassignment_rejected(ctx):
    assert ctx["reassign_error"] is not None


@when(parsers.parse('the evidence severity is changed to "{severity}"'))
def change_severity(ctx, severity):
    ctx["raw"]["evidence"][0]["severity"] = severity


@then("human review is not required")
def review_not_required(ctx):
    assert ctx["report"].requires_human_review is False


@when("the evidence is marked verified by the client")
def mark_verified(ctx):
    ctx["raw"]["evidence"][0]["verified"] = True


@then("the evidence finding reports 0 unverified records")
def zero_unverified(ctx):
    finding = next(f for f in ctx["report"].findings if f.specialist == "EvidenceCollector")
    assert "0 are not independently verified" in finding.summary
