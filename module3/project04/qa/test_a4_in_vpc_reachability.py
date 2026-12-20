"""Steps for features/a4_in_vpc_reachability.feature. Each scenario launches one Fargate task."""
import json

from pytest_bdd import given, parsers, scenarios, then, when

from a4lib import run_probe, to_check

scenarios("a4_in_vpc_reachability.feature")


@given(parsers.parse('a probe task placed in the "{group}" security group'), target_fixture="probe_group")
def probe_group(group):
    return group


@when("it attempts the connections", target_fixture="probe")
def attempt_connections(aws, stacks, probe_group, datatable):
    header, *rows = datatable
    checks = [to_check(stacks, dict(zip(header, row))) for row in rows]
    return run_probe(aws, stacks, probe_group, checks)


@then("every probe result matches its expectation")
def all_results_match(probe):
    print(json.dumps(probe, indent=1))  # evidence; shown with `pytest -s` or on failure
    assert probe["exit_code"] == 0, probe["stopped_reason"]
    assert len(probe["results"]) == probe["checks"], "missing probe results in CloudWatch"
    assert [r for r in probe["results"] if not r["pass"]] == []
