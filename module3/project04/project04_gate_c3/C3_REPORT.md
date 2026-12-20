# Project 04 Gate C3 Report — LangGraph durable incident lifecycle and human review

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Local only. LangGraph with SQLite checkpoints, deterministic specialists, CLI in separate processes. No AWS, no model. |
| Repository baseline | `project04` branch at `056ae67` |
| Data | Synthetic fixture `fixtures/incident.json` (HIGH `mcp_tool_denied`, `verified: false`) |
| Result | All 7 acceptance tests met through the CLI; graph-level probes show human review can be bypassed by non-CLI callers (C3-F1) |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`) |
| Python | 3.12.15, `~/.venvs/seir-p04` |
| LangGraph | `langgraph` 1.3.5, `langgraph-checkpoint` 4.4.1, `langgraph-checkpoint-sqlite` 3.2.0 |
| Specialists | C2 package (identical copy in C3), deterministic mode |

## Results

| Suite | Result |
|---|---|
| `python -m pytest -q` (course) | **32 passed** |
| README CLI walkthrough, each command in a new process | ✅ (below) |
| `qa/features/c3_durable_lifecycle.feature` (student, `pytest-bdd`) | **10 passed**, including 4 `known_gap` characterizations |

### CLI walkthrough (separate processes, one SQLite file)

| # | Command | Result |
|---|---|---|
| 1 | `start --event fixtures/incident.json` | `AWAITING_REVIEW`, pending `human_review`, `actions_executed: []` |
| 2 | `inspect` (new process) | `AWAITING_REVIEW`, pending `human_review`: the checkpoint survived the process exit |
| 3 | `start` again | Refused: `Case … already exists; use inspect/resume (never restart)` |
| 4 | `resume --reject --reviewer x` | Refused: Pydantic `string_too_short` |
| 5 | `resume --reject --reviewer instructor --rationale …` | `REJECTED`, decision `approved: false`, no pending node |
| 6 | `resume --approve` on the closed case | Refused: `incident already terminal; cannot resume` |
| 7 | `inspect` | `REJECTED`, `actions_executed: []` |
| 8 | `inspect` unknown incident | Refused: `unknown incident / invalid thread binding` |

### Graph-level probes (compiled graph called directly)

The CLI is one caller. C4's ECS task and any future API also call the graph, so the same lifecycle was probed through `build_graph(...).invoke(...)` (`qa/c3_harness.py`):

| Probe | Result |
|---|---|
| Malformed approval payload (`approved: "yes"`, short reviewer) | ✅ `ValidationError`; case stays `AWAITING_REVIEW`, pending `human_review` |
| **Paused HIGH case started again on the same thread with evidence severity LOW** | ❌ First state `AWAITING_REVIEW`; after the second start: `COMPLETED`, no pending node, **never reviewed**; report severity now `MEDIUM` |
| `mcp_tool_denied` event declared `LOW` | ❌ `COMPLETED` without review (C2-F1 carries into the workflow) |
| Analysis failure (live mode without opt-in raises `RuntimeError`) | ❌ Case left at `VALIDATED`, pending `analyze`; `FAILED` is never set |
| Event whose `incident_id` differs from the checkpoint thread | ❌ Accepted; paused at `AWAITING_REVIEW` under the wrong thread |

## Acceptance tests (README)

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Valid event starts exactly once per incident UUID; thread binding checked | ⚠️ | CLI: duplicate start refused, binding checked on inspect/resume. Graph: neither is enforced (C3-F1, C3-F4). |
| 2 | Checkpoint after analysis; a fresh process can read it | ✅ | Walkthrough steps 1–2 |
| 3 | HIGH/CRITICAL pause at `human_review`; invalid decision rejected | ✅ | Steps 1 and 4; malformed payload probe |
| 4 | Resume → `COMPLETED` or `REJECTED`; duplicate starts and terminal resumes blocked | ✅ (CLI) | Steps 3, 5, 6 |
| 5 | No ledger writes or remediation; `actions_executed` empty | ✅ | Every run; C2 contract `max_length=0` |
| 6 | `run_specialists()` only in the bounded node; output matched to incident/evidence IDs | ✅ | `graph.py:27-32`: `analyze` calls `validate_report_against_event` and rejects any executed action |
| 7 | Operator identity is a classroom string, not authenticated | ✅ (acknowledged) | `HumanDecision.reviewer` pattern `^[a-zA-Z0-9._@-]+$`; any operator can type any name |

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| C3-F1 | **High** | **Human review can be bypassed by restarting a paused case.** The duplicate-start guard exists only in the CLI (`cli.py:59-61`), as a check-then-act. Calling the graph again on the same thread with a new input replaces the paused HIGH case and, with severity lowered, routes to `auto_complete`: `COMPLETED`, never reviewed. C4's `pg_cli.py` has the same CLI-only guard and an identical `graph.py`, so two concurrent `start` tasks could race past it. | Enforce in the graph: reject a new input when the thread already has state (first node checks `get_state`), or start with a `Command` that only resumes. Add a database uniqueness constraint (C1's idempotent inbox) in C4. |
| C3-F2 | Medium | **Client-declared severity still decides review** (C2-F1): `route_review` trusts `report.requires_human_review`, so a LOW-declared `mcp_tool_denied` event completes unreviewed | Route to review when any evidence is a security event type or the event's declared severity is HIGH or above, regardless of the report |
| C3-F3 | Medium | **`FAILED` is defined but never set.** An analysis exception leaves the case `VALIDATED` with `analyze` pending; nothing marks failure, counts retries or alerts, which C1's `RETRY_WAIT → FAILED` design requires | Catch analysis errors, record a reason and retry count, and transition to `FAILED` when the budget is exhausted |
| C3-F4 | Low | The graph does not check that `event.incident_id` equals `thread_id`; only the CLI does, and only on inspect/resume | Validate binding in `validate_event` using the run config |
| C3-F5 | Low | Reviewer identity is unauthenticated (acceptance test 7) and the decision rationale is free text stored in the checkpoint | C4 must bind OIDC identity before any approval matters |
| C3-F6 | Info | A checkpoint is mutable state, not an audit log (README); C3 emits no audit events for start/review/close | External, append-only audit trail (Gate D) |

## Declarations

- [x] Synthetic data only; no network calls, no model calls, no AWS.
- [x] No course files modified in this gate; student additions are in `module3/project04/qa/` (`c3_harness.py`, feature and steps).
- [x] Graph-level bypasses are characterized locally; they are not claimed to have been exploited in any deployed system.
