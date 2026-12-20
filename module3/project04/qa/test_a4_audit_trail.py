"""Steps for features/a4_audit_trail.feature."""
import json
import time

from pytest_bdd import given, parsers, scenarios, then

scenarios("a4_audit_trail.feature")

AUDIT_FIELDS = {"schema_version", "event_id", "timestamp", "correlation_id", "component", "operation",
                "outcome", "reason_code", "status_code", "duration_ms"}
LOG_GROUPS = {"gateway": "McpLogs", "bank": "BankLogs"}


@given("audit events from the last 60 minutes are collected from the gateway and bank log groups",
       target_fixture="audit")
def collect_audit(aws, stacks):
    logs, start = aws.client("logs"), int((time.time() - 3600) * 1000)
    collected = {}
    for source, logical_id in LOG_GROUPS.items():
        pages = logs.get_paginator("filter_log_events").paginate(
            logGroupName=stacks["a4"]["resources"][logical_id], startTime=start)
        lines = [e["message"] for page in pages for e in page["events"]]
        events = []
        for line in lines:
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            if isinstance(parsed, dict) and "schema_version" in parsed:
                events.append(parsed)
        collected[source] = {"lines": lines, "events": events}
    return collected


@then(parsers.parse('the {source} log group contains at least one "{outcome}" audit event'))
def has_audit_event(audit, source, outcome):
    assert any(e["outcome"] == outcome for e in audit[source]["events"]), f"no {outcome} events in {source} logs"


@then('every gateway "allow" event has a bank event with the same correlation_id')
def correlated(audit):
    allowed = [e["correlation_id"] for e in audit["gateway"]["events"] if e["outcome"] == "allow"]
    bank_ids = {e["correlation_id"] for e in audit["bank"]["events"]}
    assert allowed, "no gateway allow events to correlate"
    assert [cid for cid in allowed if cid not in bank_ids] == []


@then("every audit event has exactly the 10 schema fields")
def strict_schema(audit):
    events = audit["gateway"]["events"] + audit["bank"]["events"]
    assert events
    assert [sorted(set(e) ^ AUDIT_FIELDS) for e in events if set(e) != AUDIT_FIELDS] == []


@then("no log line contains the value of any A4 secret")
def no_secret_values(aws, stacks, audit):
    secrets = aws.client("secretsmanager")
    lines = [line for source in audit.values() for line in source["lines"]]
    hits = {}
    for logical_id in ("SharedToken", "ReaderSecret", "CursorSecret"):
        value = secrets.get_secret_value(SecretId=stacks["a4"]["resources"][logical_id])["SecretString"]
        hits[logical_id] = sum(value in line for line in lines)
        del value
    assert hits == {"SharedToken": 0, "ReaderSecret": 0, "CursorSecret": 0}


@then(parsers.parse('no log line contains any of "{patterns}"'))
def no_sensitive_patterns(audit, patterns):
    lines = [line for source in audit.values() for line in source["lines"]]
    counts = {p.strip(): sum(p.strip() in line for line in lines) for p in patterns.split(",")}
    assert counts == {p: 0 for p in counts}
