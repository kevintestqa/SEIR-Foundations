"""Graph-level probes for features/c3_durable_lifecycle.feature.

Run with the C3 package directory as cwd (the step definitions do this in a subprocess, so C3's
`common`/`crews`/`workflows` packages never clash with C2 or C4 in the pytest process).
Prints one JSON object. Usage: python c3_harness.py <probe>
"""
import copy
import json
import sys
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from workflows.graph import build_graph

RAW = json.load(open("fixtures/incident.json"))


def _run(graph, event, thread, mode="deterministic"):
    error = None
    try:
        graph.invoke({"event": event, "mode": mode, "status": "RECEIVED", "actions_executed": []},
                     {"configurable": {"thread_id": thread}})
    except Exception as exc:
        error = type(exc).__name__
    return error


def _state(graph, thread):
    snap = graph.get_state({"configurable": {"thread_id": thread}})
    values = snap.values or {}
    return {"status": values.get("status"), "pending": list(snap.next), "reviewed": "decision" in values,
            "severity": (values.get("report") or {}).get("overall_severity"),
            "event_incident_id": (values.get("event") or {}).get("incident_id")}


def _low(event):
    event = copy.deepcopy(event)
    event["evidence"][0]["severity"] = "LOW"
    return event


def low_severity_denied():
    g = build_graph(InMemorySaver())
    event = _low(RAW)
    error = _run(g, event, event["incident_id"])
    return {"error": error, **_state(g, event["incident_id"])}


def analysis_failure():
    g = build_graph(InMemorySaver())
    error = _run(g, copy.deepcopy(RAW), RAW["incident_id"], mode="crewai")  # live path without opt-in raises
    return {"error": error, **_state(g, RAW["incident_id"])}


def restart_paused_case():
    g = build_graph(InMemorySaver())
    _run(g, copy.deepcopy(RAW), RAW["incident_id"])
    first = _state(g, RAW["incident_id"])
    error = _run(g, _low(RAW), RAW["incident_id"])  # same incident, same thread, downgraded severity
    return {"first": first, "error": error, **_state(g, RAW["incident_id"])}


def thread_mismatch():
    g = build_graph(InMemorySaver())
    event = copy.deepcopy(RAW)
    event["incident_id"] = str(uuid.uuid4())
    error = _run(g, event, "unrelated-thread")
    return {"error": error, "thread": "unrelated-thread", **_state(g, "unrelated-thread")}


def bad_resume_payload():
    g = build_graph(InMemorySaver())
    _run(g, copy.deepcopy(RAW), "probe-thread")
    error = None
    try:
        g.invoke(Command(resume={"approved": "yes", "reviewer": "x"}), {"configurable": {"thread_id": "probe-thread"}})
    except Exception as exc:
        error = type(exc).__name__
    return {"error": error, **_state(g, "probe-thread")}


PROBES = {f.__name__: f for f in (low_severity_denied, analysis_failure, restart_paused_case,
                                  thread_mismatch, bad_resume_payload)}

if __name__ == "__main__":
    print(json.dumps(PROBES[sys.argv[1]]()))
