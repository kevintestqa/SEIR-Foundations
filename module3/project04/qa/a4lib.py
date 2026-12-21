"""Helpers shared by the A4 step definitions. Read-only AWS calls, except run_probe (one Fargate task)."""
import json
import re
import time
from pathlib import Path

MCP_URL = "http://mcp.seir.internal:8000/mcp"
HOSTS = {"mcp": "mcp.seir.internal", "bank-read": "bank-read.seir.internal"}
PROBE_SOURCE = Path(__file__).with_name("probe.py").read_text()


def group_id(stacks, name):
    """Map a feature-file security group name to its ID."""
    if name in ("McpSG", "BankSG", "SmokeSG"):
        return stacks["a4"]["outputs"][name]
    if name == "Lab03TaskSG":
        return stacks["base"]["outputs"]["TaskSecurityGroupId"]
    if name == "DatabaseSG":
        return stacks["base"]["resources"]["DatabaseSecurityGroup"]
    raise KeyError(f"unknown security group name: {name}")


def secret_arn(stacks, name):
    if name == "DbAdminSecret":
        return stacks["base"]["outputs"]["DbSecretArn"]
    return stacks["a4"]["resources"][name]


def flatten_rules(permissions):
    """IpPermissions -> {(protocol, from_port, to_port, source_or_destination)}."""
    rules = set()
    for p in permissions:
        key = (p["IpProtocol"], p.get("FromPort", -1), p.get("ToPort", -1))
        for g in p.get("UserIdGroupPairs", []):
            rules.add((*key, g["GroupId"]))
        for r in p.get("IpRanges", []):
            rules.add((*key, r["CidrIp"]))
        for r in p.get("Ipv6Ranges", []):
            rules.add((*key, r["CidrIpv6"]))
        for r in p.get("PrefixListIds", []):
            rules.add((*key, r["PrefixListId"]))
    return rules


def permits_port(rule, port):
    protocol, low, high, _ = rule
    return protocol == "-1" or (protocol in ("tcp", "6") and low <= port <= high)


def simulate(aws, stacks, role, action, resource):
    """IAM policy simulation for a stack role; returns allowed / implicitDeny / explicitDeny."""
    iam = aws.client("iam")
    arn = iam.get_role(RoleName=stacks["a4"]["resources"][role])["Role"]["Arn"]
    result = iam.simulate_principal_policy(PolicySourceArn=arn, ActionNames=[action], ResourceArns=[resource])
    return result["EvaluationResults"][0]["EvalDecision"]


def to_check(stacks, row):
    """Turn one feature-table row into a probe.py check."""
    check, target, expect = row["check"], row["target"].strip(), row["expect"].strip()
    if check == "tcp":
        host, port = target.rsplit(":", 1)
        host = stacks["base"]["outputs"]["DatabaseEndpoint"] if host == "database" else HOSTS[host]
        return {"check": "tcp", "host": host, "port": int(port), "expect": expect}
    if check == "http":
        service, path = target.split(" ", 1)
        return {"check": "http", "url": f"http://{HOSTS[service]}:8765{path}", "expect": int(expect)}
    if check == "mcp_tools":
        return {"check": "mcp_tools", "url": MCP_URL, "expect": sorted(t.strip() for t in expect.split(","))}
    if check == "mcp_call":
        tool, *pairs = target.split()
        args = {}
        for pair in pairs:
            key, value = pair.split("=", 1)
            args[key] = int(value) if re.fullmatch(r"-?\d+", value) else value
        return {"check": "mcp_call", "url": MCP_URL, "tool": tool, "args": args, "expect": expect}
    raise ValueError(f"unknown check type: {check}")


def run_probe(aws, stacks, group, checks):
    """Run probe.py in a one-off A4 SmokeTask placed in `group`; return exit code and parsed results."""
    a4 = stacks["a4"]["outputs"]
    result = run_task_probe(aws, cluster=a4["ClusterArn"], task_definition=a4["SmokeTaskArn"], container="smoke",
                            subnets=[a4["PrivateSubnetA"], a4["PrivateSubnetB"]],
                            security_group=group_id(stacks, group), log_group=stacks["a4"]["resources"]["OpsLogs"],
                            stream_prefix="smoke", source=PROBE_SOURCE, checks=checks)
    return {"group": group, **result}


def run_task_probe(aws, *, cluster, task_definition, container, subnets, security_group, log_group,
                   stream_prefix, source=None, checks=(), command=None, wait=True):
    """Run `python -c <source> <checks>` (or `command`) in a one-off Fargate task; collect CloudWatch lines.

    With wait=False, returns {"task": arn} immediately (for concurrency tests); call collect_task() later.
    """
    ecs = aws.client("ecs")
    response = ecs.run_task(
        cluster=cluster, launchType="FARGATE", taskDefinition=task_definition, startedBy="seir-qa-probe",
        networkConfiguration={"awsvpcConfiguration": {
            "subnets": subnets, "securityGroups": [security_group], "assignPublicIp": "DISABLED"}},
        overrides={"containerOverrides": [
            {"name": container, "command": command or ["python", "-c", source, json.dumps(list(checks))]}]})
    if response["failures"]:
        raise RuntimeError(f"run_task failed: {response['failures']}")
    task_arn = response["tasks"][0]["taskArn"]
    if not wait:
        return {"task": task_arn}
    return collect_task(aws, cluster=cluster, task_arn=task_arn, container=container, log_group=log_group,
                        stream_prefix=stream_prefix, checks=checks)


def collect_task(aws, *, cluster, task_arn, container, log_group, stream_prefix, checks=()):
    """Wait for a probe task to stop; return exit code, raw log lines and parsed JSON result lines."""
    ecs = aws.client("ecs")
    ecs.get_waiter("tasks_stopped").wait(cluster=cluster, tasks=[task_arn],
                                         WaiterConfig={"Delay": 6, "MaxAttempts": 60})
    task = ecs.describe_tasks(cluster=cluster, tasks=[task_arn])["tasks"][0]

    logs = aws.client("logs")
    group_name = log_group
    stream = f"{stream_prefix}/{container}/{task_arn.rsplit('/', 1)[-1]}"
    results, lines = [], []
    for _ in range(10):  # CloudWatch delivery can lag the task stopping
        try:
            events = logs.get_log_events(logGroupName=group_name, logStreamName=stream, startFromHead=True)["events"]
        except logs.exceptions.ResourceNotFoundException:
            events = []
        lines = [e["message"] for e in events]
        results = [json.loads(m) for m in lines if m.startswith("{") and m.endswith("}")]
        if (checks and len(results) >= len(checks)) or (not checks and lines):
            break
        time.sleep(3)
    return {"task": task_arn, "exit_code": task["containers"][0].get("exitCode"),
            "stopped_reason": task.get("stoppedReason"), "checks": len(checks), "results": results, "lines": lines}
