"""Steps for features/c4_cloud_lifecycle.feature. Each step launches one-off C4 ECS tasks."""
import json
import os

import pytest
from botocore.exceptions import ClientError
from pytest_bdd import given, parsers, scenarios, then, when

from a4lib import collect_task, run_task_probe

scenarios("c4_cloud_lifecycle.feature")

INCIDENT = "eb5e6a8c-e025-4515-90be-24130246a9e7"
STACKS = {"base": os.getenv("BASE_STACK", "seir-m3-lab03-gate02"), "c4": os.getenv("C4_STACK", "seir-m3-project04-c4")}

NETWORK_PROBE = """
import json, os, socket, sys
def tcp(host, port):
    try:
        socket.create_connection((host, port), 5).close(); return "open"
    except socket.timeout:
        return "blocked"
    except OSError as e:
        return f"error:{type(e).__name__}"
print(json.dumps({"checkpoint_db": tcp(os.environ["CHECKPOINT_HOST"], 5432), "banking_db": tcp(sys.argv[1], 5432)}))
"""

BYPASS_PROBE = """
import copy, json, uuid
from workflows.pg_cli import open_graph
raw = json.load(open("fixtures/incident.json"))
event = copy.deepcopy(raw); event["incident_id"] = str(uuid.uuid4())
cfg = {"configurable": {"thread_id": event["incident_id"]}}
start = lambda e: {"event": e, "mode": "deterministic", "status": "RECEIVED", "actions_executed": []}
with open_graph() as (saver, graph):
    graph.invoke(start(event), cfg)
    first = graph.get_state(cfg).values["status"]
    low = copy.deepcopy(event); low["evidence"][0]["severity"] = "LOW"
    graph.invoke(start(low), cfg)
    snap = graph.get_state(cfg)
    print(json.dumps({"incident_id": event["incident_id"], "first": first, "final": snap.values["status"],
                      "pending": list(snap.next), "reviewed": "decision" in snap.values}))
"""


@pytest.fixture(scope="module")
def c4env(aws):
    cfn, env = aws.client("cloudformation"), {}
    for key, name in STACKS.items():
        try:
            stack = cfn.describe_stacks(StackName=name)["Stacks"][0]
        except ClientError:
            pytest.skip(f"stack {name} is not deployed")
        resources = cfn.describe_stack_resources(StackName=name)["StackResources"]
        env[key] = {"outputs": {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])},
                    "resources": {r["LogicalResourceId"]: r["PhysicalResourceId"] for r in resources}}
    return env


@pytest.fixture(scope="module")
def shared():
    return {}


def _launch(aws, env, command, wait=True):
    base, c4 = env["base"]["outputs"], env["c4"]
    common = dict(cluster=base["ClusterName"], container="incident", log_group=c4["resources"]["LogGroup"],
                  stream_prefix="incident")
    if not wait:
        return run_task_probe(aws, task_definition=c4["outputs"]["IncidentTask"], subnets=[base["PrivateSubnetA"]],
                              security_group=c4["outputs"]["TaskSecurityGroup"], command=command, wait=False, **common)
    return run_task_probe(aws, task_definition=c4["outputs"]["IncidentTask"], subnets=[base["PrivateSubnetA"]],
                          security_group=c4["outputs"]["TaskSecurityGroup"], command=command, **common)


def _collect(aws, env, task_arn):
    base, c4 = env["base"]["outputs"], env["c4"]
    return collect_task(aws, cluster=base["ClusterName"], task_arn=task_arn, container="incident",
                        log_group=c4["resources"]["LogGroup"], stream_prefix="incident")


def _cli(*args):
    return ["python", "-m", "workflows.pg_cli", *args]


def _json(result):
    """pg_cli prints indented JSON across many log lines; rebuild it."""
    text = "\n".join(result["lines"])
    start = text.find("{")
    return json.loads(text[start:text.rfind("}") + 1]) if start >= 0 else {}


def _text(result):
    return "\n".join(result["lines"])


@given("the C4 stack is deployed with the checkpoint schema migrated")
def deployed(c4env):
    assert c4env["c4"]["outputs"]["IncidentTask"]


@when("two start tasks for the fixture incident are launched at the same time", target_fixture="starts")
def concurrent_starts(aws, c4env, shared):
    cmd = _cli("start", "--event", "fixtures/incident.json", "--mode", "deterministic")
    launched = [_launch(aws, c4env, cmd, wait=False) for _ in range(2)]
    results = [_collect(aws, c4env, t["task"]) for t in launched]
    shared["starts"] = results
    return results


@then(parsers.parse('exactly one start task exits 0 with status "{status}"'))
def one_winner(starts, shared, status):
    winners = [r for r in starts if r["exit_code"] == 0]
    assert len(winners) == 1, [r["exit_code"] for r in starts]
    assert _json(winners[0])["status"] == status
    shared["winner_task"] = winners[0]["task"]


@then("the other start task is refused")
def loser_refused(starts):
    loser = next(r for r in starts if r["exit_code"] != 0)
    assert "already being advanced" in _text(loser) or "already exists" in _text(loser), _text(loser)[-400:]


@when("an inspect task runs for the fixture incident", target_fixture="result")
def inspect(aws, c4env):
    return _launch(aws, c4env, _cli("inspect", "--incident-id", INCIDENT))


@then("it ran in a different task than the winning start")
def different_task(result, shared):
    assert result["task"] != shared["winner_task"]


@then(parsers.parse('it reports status "{status}" with pending node "{node}"'))
def reports_pending(result, status, node):
    state = _json(result)
    assert result["exit_code"] == 0 and (state["status"], state["pending_nodes"]) == (status, [node])


@when(parsers.parse('a resume task rejects the fixture incident as reviewer "{reviewer}"'), target_fixture="result")
def resume_reject(aws, c4env, reviewer):
    return _launch(aws, c4env, _cli("resume", "--incident-id", INCIDENT, "--reject", "--reviewer", reviewer,
                                    "--rationale", "Need independent evidence"))


@then(parsers.parse('it reports status "{status}" with no executed actions'))
def reports_terminal(result, status):
    state = _json(result)
    assert result["exit_code"] == 0 and (state["status"], state["actions_executed"]) == (status, [])


@then(parsers.parse('a second resume task is refused with "{message}"'))
def second_resume(aws, c4env, message):
    result = _launch(aws, c4env, _cli("resume", "--incident-id", INCIDENT, "--approve", "--reviewer", "instructor",
                                      "--rationale", "Trying to flip the outcome"))
    assert result["exit_code"] != 0 and message in _text(result), _text(result)[-400:]


@then(parsers.parse('a new start task for the fixture incident is refused with "{message}"'))
def restart_refused(aws, c4env, message):
    result = _launch(aws, c4env, _cli("start", "--event", "fixtures/incident.json"))
    assert result["exit_code"] != 0 and message in _text(result), _text(result)[-400:]


@when("I read the C4 task definitions", target_fixture="definitions")
def task_definitions(aws, c4env):
    ecs = aws.client("ecs")
    return {key: ecs.describe_task_definition(taskDefinition=c4env["c4"]["outputs"][key])["taskDefinition"]
            for key in ("IncidentTask", "ProvisionTask")}


@then(parsers.parse('the incident task\'s only secret is "{name}"'))
def incident_secrets(definitions, name):
    secrets = [s for c in definitions["IncidentTask"]["containerDefinitions"] for s in c.get("secrets", [])]
    assert [s["name"] for s in secrets] == [name]


@then("the database master secret is injected only into the provision task")
def master_secret(definitions, c4env, aws):
    master = aws.client("rds").describe_db_instances(
        DBInstanceIdentifier=c4env["c4"]["resources"]["WorkflowDB"])["DBInstances"][0]["MasterUserSecret"]["SecretArn"]
    refs = {key: [s["valueFrom"] for c in d["containerDefinitions"] for s in c.get("secrets", [])]
            for key, d in definitions.items()}
    assert not any(master in r for r in refs["IncidentTask"])
    assert any(master in r for r in refs["ProvisionTask"])


@when("a network probe runs in the incident task", target_fixture="network")
def network_probe(aws, c4env):
    result = _launch(aws, c4env, ["python", "-c", NETWORK_PROBE, c4env["base"]["outputs"]["DatabaseEndpoint"]])
    assert result["exit_code"] == 0, _text(result)[-400:]
    return result["results"][-1]


@then(parsers.parse('the checkpoint database is "{checkpoint}" and the banking database is "{banking}"'))
def network_result(network, checkpoint, banking):
    assert (network["checkpoint_db"], network["banking_db"]) == (checkpoint, banking)


@when("a graph probe in the incident task restarts a paused HIGH case with LOW severity", target_fixture="bypass")
def bypass_probe(aws, c4env):
    result = _launch(aws, c4env, ["python", "-c", BYPASS_PROBE])
    assert result["exit_code"] == 0, _text(result)[-400:]
    return result["results"][-1]


@then(parsers.parse('the probe\'s first status was "{first}" and its final status is "{final}"'))
def bypass_statuses(bypass, first, final):
    assert (bypass["first"], bypass["final"], bypass["pending"]) == (first, final, [])


@then("the probed case was never reviewed")
def bypass_unreviewed(bypass):
    assert bypass["reviewed"] is False
