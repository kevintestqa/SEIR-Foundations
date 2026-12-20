"""Steps for features/b3_in_vpc_identity.feature. Probe scenarios launch one Fargate task each."""
import json
import os
import re
import time
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from pytest_bdd import given, parsers, scenarios, then, when

from a4lib import run_task_probe

scenarios("b3_in_vpc_identity.feature")

STACKS = {"a4": os.getenv("A4_STACK", "seir-m3-project04-a4"), "b3": os.getenv("B3_STACK", "seir-m3-project04-b3"),
          "base": os.getenv("BASE_STACK", "seir-m3-lab03-gate02"),
          "identity": os.getenv("IDENTITY_STACK", "seir-m3-project04-identity"),
          "probe": os.getenv("B3_PROBE_STACK", "seir-m3-project04-qa-b3-probe")}
HOSTS = {"mcp-auth": "mcp-auth.seir-b3.internal", "bank": "bank.seir-b3.internal"}
PROBE_SOURCE = Path(__file__).with_name("b3_probe.py").read_text()


@pytest.fixture(scope="module")
def b3env(aws):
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


def _to_check(env, row):
    check, tok, target, expect = row["check"], row["token"], row["target"].strip(), row["expect"].strip()
    if check == "mcp":
        return {"check": "mcp", "expect": expect}
    if check == "call":
        tool, *pairs = target.split()
        args = {k: int(v) if re.fullmatch(r"-?\d+", v) else v for k, v in (p.split("=", 1) for p in pairs)}
        return {"check": "call", "token": tok, "tool": tool, "args": args, "expect": int(expect)}
    if check == "tls":
        ca, sni = target.split()
        return {"check": "tls", "ca": ca, "sni": sni, "expect": expect}
    if check == "tcp":
        host, port = target.rsplit(":", 1)
        host = env["base"]["outputs"]["DatabaseEndpoint"] if host == "database" else HOSTS[host]
        return {"check": "tcp", "host": host, "port": int(port), "expect": expect}
    raise ValueError(f"unknown check {check}")


@given("the A4, B3 and identity stacks are deployed with the B3 probe task")
def deployed(b3env):
    assert b3env["probe"]["outputs"]["ProbeTaskArn"]


@given(parsers.parse('a B3 probe task placed in the "{group}" security group'), target_fixture="probe_group")
def probe_group(b3env, group):
    return b3env["b3"]["outputs"][group]


@when("it runs the checks", target_fixture="probe")
def run_checks(aws, b3env, probe_group, datatable):
    header, *rows = datatable
    checks = [_to_check(b3env, dict(zip(header, row))) for row in rows]
    a4 = b3env["a4"]["outputs"]
    return run_task_probe(aws, cluster=b3env["b3"]["outputs"]["ClusterArn"],
                          task_definition=b3env["probe"]["outputs"]["ProbeTaskArn"], container="probe",
                          subnets=[a4["PrivateSubnetA"], a4["PrivateSubnetB"]], security_group=probe_group,
                          log_group=b3env["probe"]["outputs"]["ProbeLogGroup"], stream_prefix="probe",
                          source=PROBE_SOURCE, checks=checks)


@then("every B3 probe result matches its expectation")
def all_match(probe):
    print(json.dumps(probe, indent=1))  # evidence; shown with `pytest -s` or on failure
    assert probe["exit_code"] == 0, probe["stopped_reason"]
    assert len(probe["results"]) == probe["checks"], "missing probe results in CloudWatch"
    assert [r for r in probe["results"] if not r["pass"]] == []


@when("I read the legacy A4 MCP service", target_fixture="legacy")
def legacy_service(aws, b3env):
    return aws.client("ecs").describe_services(cluster=b3env["b3"]["outputs"]["ClusterArn"],
                                               services=[b3env["a4"]["outputs"]["McpServiceName"]])["services"][0]


@then("it has zero running tasks")
def zero_running(legacy):
    assert (legacy["desiredCount"], legacy["runningCount"]) == (0, 0)


@given("B3 log events from the last 60 minutes are collected", target_fixture="b3logs")
def collect_logs(aws, b3env):
    # B3_AUDIT_WINDOW_MIN narrows the window, e.g. to only the period after a redeploy.
    minutes = int(os.getenv("B3_AUDIT_WINDOW_MIN", "60"))
    logs, start, lines = aws.client("logs"), int((time.time() - minutes * 60) * 1000), {}
    for key in ("GatewayLogs", "BankLogs", "OpaLogs"):
        pages = logs.get_paginator("filter_log_events").paginate(
            logGroupName=b3env["b3"]["resources"][key], startTime=start)
        lines[key] = [e["message"] for page in pages for e in page["events"]]
    return lines


def _events(lines):
    events = []
    for line in lines:
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


@then(parsers.parse('the proxy log contains "{first}" and "{second}" events'))
def proxy_outcomes(b3logs, first, second):
    outcomes = {e.get("outcome") for e in _events(b3logs["GatewayLogs"]) if e.get("component") == "mcp_auth_proxy"}
    assert {first, second} <= outcomes, f"proxy outcomes seen: {outcomes}"


@then("the bank log contains audit events")
def bank_audit(b3logs):
    assert [e for e in _events(b3logs["BankLogs"]) if e.get("component") == "bank_read"], "no bank_read audit events"


@then("no B3 log line contains the value of any B3 or identity secret")
def no_secret_values(aws, b3env, b3logs):
    sm = aws.client("secretsmanager")
    lines = [line for group in b3logs.values() for line in group]
    hits = {}
    for name in ("SharedToken", "ReaderSecret", "CursorSecret"):
        value = sm.get_secret_value(SecretId=b3env["a4"]["resources"][name])["SecretString"]
        hits[name] = sum(value in line for line in lines)
    creds = json.loads(sm.get_secret_value(
        SecretId=b3env["identity"]["outputs"]["ClientCredentialsSecretArn"])["SecretString"])
    for name in ("observer_secret", "other_secret"):
        hits[name] = sum(creds[name] in line for line in lines)
    hits["PRIVATE KEY"] = sum("PRIVATE KEY" in line for line in lines)
    del creds
    assert hits == {k: 0 for k in hits}


@then(parsers.parse('no B3 log line contains any of "{patterns}"'))
def no_patterns(b3logs, patterns):
    lines = [line for group in b3logs.values() for line in group]
    counts = {p.strip(): sum(p.strip() in line for line in lines) for p in patterns.split(",")}
    assert counts == {p: 0 for p in counts}
