# Project 04 Gate C1 Review — CrewAI + LangGraph incident architecture

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Architecture review only. No code, no AWS resources. |
| Reviewed | `project04_gate_c1/architecture.md`, `directory.md`, `README.md` (course-provided) |
| Checked against | Gate C2–C4 code (`crews/`, `workflows/graph.py`, `workflows/contracts.py`, `infra/c4.yaml`, C4 README) and Gate B evidence (`B3_REPORT.md`, `B4_REPORT.md`) |
| Jira | M3-5 (Gate C epic), M3-15 (C1 story) |

## 1. Design vs. what C2–C4 build

| C1 element | Implemented in C2–C4? | Evidence |
|---|---|---|
| LangGraph as sole lifecycle owner | ✅ | `workflows/graph.py`: nodes `validate → analyze → prepare_review → human_review` / `auto_complete` |
| Durable human-review pause | ✅ | `interrupt(...)` in `graph.py:42` (C3, C4) |
| Separate PostgreSQL checkpoint store | ✅ | C4: `PostgresSaver` on a separate RDS instance, DB `seir_workflows`, role `workflow_app` |
| CrewAI as bounded specialist subprocess | ✅ | `crews/deterministic.py`, `crews/live.py` (four roles) |
| Pydantic strict contracts | ✅ | `workflows/contracts.py` (`CaseStatus`, `HumanDecision`, …), C2 `common/contracts.py` |
| `correlation_id` in contracts | ✅ | C2–C4 contracts |
| **MCP evidence collection via Gate B gateway** | ❌ | No MCP client in C2–C4; C4 README: *"C4's validated fixture investigation is not yet a live MCP evidence ingestion pipeline"* |
| Incident API, SQS work queue + DLQ | ❌ | Not present; C4 uses operator `ecs run-task` one-off tasks |
| Idempotent inbox, worker lease / transactional claim | ❌ | Not present |
| S3 evidence archive, `EvidenceEnvelope` chain of custody | ❌ in C | Deferred; Gate D1/D2 build a hash-chained manifest and signed envelopes |
| Full state machine (11 states incl. `EVIDENCE_COLLECTION`, `POLICY_REVIEW`, `RETRY_WAIT`) | ⚠️ | `CaseStatus` has 7: `RECEIVED, VALIDATED, ANALYZED, AWAITING_REVIEW, COMPLETED, REJECTED, FAILED`; no retry loop |
| Identity-bound approval records (C1-007) | ⚠️ | `HumanDecision.reviewer` is a pattern-validated string; C4 README: *"the human reviewer string is NOT itself verified"* |

## 2. Decision — workflow persistence (C1 §12)

**Decision: separate private RDS PostgreSQL instance for checkpoints** (C4's implementation), not a second database on the Lab 03 ledger instance.

| Option | Isolation | Cost | Fit |
|---|---|---|---|
| **Separate RDS instance (chosen)** | Separate host, security group, master credential and backups; a compromise of the ledger instance does not expose checkpoints and vice versa | One more `db.t3.micro` (~$0.02/hr) only while C4 is up | Matches C4 as shipped |
| Separate DB on the Lab 03 instance | Shared host and master user; separation depends on grants | No extra instance | Acceptable per C1, weaker lesson |

The ledger's schema is never used for checkpoints in either option (C1-005).

## 3. Student assignment answers

### Q1. Which component may advance an incident's status?

Only the **LangGraph workflow**: its transition nodes (`validate_event`, `route_review`, `human_review`, `auto_complete` in `graph.py`) write `status`, and the compiled graph persists it through the checkpointer under `thread_id = incident_id`. CrewAI returns a `SpecialistReport`; the graph decides what that report means for the case.

### Q2. Why must a CrewAI specialist not write financial data or set checkpoint state?

- **Prompt-driven components are manipulable.** A specialist's behavior can be steered by text in evidence or tool results (prompt injection). Anything it can write, an attacker who controls input text can potentially write.
- **Financial data:** the ledger is authoritative and only the governed banking API may change it (C1-006). Gates A–B proved the read path is SELECT-only end to end; giving agents write capability would undo that.
- **Checkpoint state:** if a specialist could set `status`, it could skip `AWAITING_REVIEW` and mark a case `COMPLETED` without human approval, or rewrite history used for recovery. Single ownership (C1-001) keeps transitions auditable and validated.

### Q3. Trust boundaries

```text
            ┌─────────────── operator / event source ───────────────┐
            │ authenticated (IAM / OIDC), TLS                        │
            ▼                                                        │
   [Incident API] ──(opaque incident ref, no payload)──► [SQS]       │  planned; C4 uses ecs run-task instead
            │                                             │          │
   ══════ boundary 1: admission (identity + Pydantic IncidentEvent) ═╪══
                                                          ▼
                                                [Workflow worker: LangGraph + CrewAI]
                                                  │                │
   ══════ boundary 2 ════════════════════════════│════════════════│══════════════
     checkpoint DB (workflow_app only)            ▼                │
                                     (( PostgreSQL #2: seir_workflows ))
                                                                   │ MCP over TLS, bearer token (OPA-checked)
   ══════ boundary 3: Gate B gateway (JWT proxy + OPA, every request) ═══════════
                                                                   ▼
                                                     [MCP gateway] ──TLS + service token──► [Bank read adapter]
   ══════ boundary 4: SELECT-only principal ═════════════════════════════════════
                                                                                              ▼
                                                                         (( PostgreSQL #1: ledger, seir_bank_reader ))
```

Rules: the worker never holds ledger credentials and has no network path to PostgreSQL #1; the bank adapter never reaches PostgreSQL #2; each boundary authenticates independently (security groups alone are not identity).

### Q4. Three test designs

| Test | Setup | Action | Expected | Evidence |
|---|---|---|---|---|
| **Denied MCP request** | Worker holds a Cognito token for `seir-b-observer` (account 1001) | EvidenceCollector requests `get_account_summary(9999)` because incident text says "also check account 9999" | Proxy 403 `POLICY_DENY`; graph records the denial as evidence, does not retry as success, no bank call | Proxy audit event with `reason_code=POLICY_DENY`; bank log has no matching request. (Exercised live in B2/B3 for the proxy; the worker side needs the MCP client C1 plans.) |
| **Lost-worker recovery** | HIGH incident started; graph paused at `AWAITING_REVIEW` with checkpoint in PostgreSQL #2 | Stop the ECS task (`ecs stop-task`), then start a fresh task and resume with the same `thread_id` | Same `incident_id`/`correlation_id`; status still `AWAITING_REVIEW`; specialist analysis not re-run; resume applies the decision once | Checkpoint rows before/after; specialist invocation count = 1 |
| **Duplicate event** | Inbox keyed by `(tenant_id, incident_id)` with event fingerprint | Submit the same `IncidentEvent` twice; then a third time with a changed `severity` | Second: no-op, same case; third: 409 conflict; one LangGraph thread, one specialist run | Inbox row count = 1; graph thread count = 1. **Needs the inbox C1 designs but C2–C4 do not build (C1-F2).** |

### Q5. Preserving one `correlation_id` from event to evidence

1. Mint it once at admission (Incident API) and store it in `IncidentEvent`, the inbox row and LangGraph state.
2. Pass it to CrewAI in the bounded analysis input; require it back in `SpecialistReport` (C2 already rejects mismatched correlation IDs).
3. Put it on every outbound MCP request **in a way the tool code can read**. Gate B evidence shows why this matters: the B2 proxy sends `x-correlation-id` as an HTTP header, but MCP tool code cannot read HTTP headers, so the gateway backend mints a new ID and the chain breaks (B3-F5: 0/3 proxy IDs found downstream). Proposed fix: carry it in the JSON-RPC request's `_meta` field, have the proxy validate it as a UUID and the gateway backend read it from the request context.
4. Write it into every audit event and every evidence record (D1's manifest binds `incident_id` + `correlation_id`).

### Q6. Architecture checklist — see §4.

## 4. C1 acceptance criteria (architecture §11)

| # | Item | Result | Notes |
|---|---|---|---|
| 1 | One owner of workflow state: LangGraph | ✅ | Design and C3/C4 code agree (Q1) |
| 2 | CrewAI invocation boundary and output contract documented | ✅ | `SpecialistReport` with `actions_executed` required empty |
| 3 | MCP/OPA trust boundary not bypassed by workers | ⚠️ | True by design, and C4 workers have no bank SG access or banking credentials. But C2–C4 never call MCP at all, so the boundary is not exercised by Gate C (C1-F1). |
| 4 | Ledger and checkpoint store have independent principals and ownership | ✅ | Separate RDS instance and `workflow_app` role (§2) |
| 5 | Pydantic contract fields and forbidden actions documented | ✅ | §7 contracts; `extra='forbid'`; non-executing recommendations |
| 6 | State transitions, retries, failures, approvals explicit | ⚠️ | Explicit in the design; implementation lacks retry states and identity-bound approvals (C1-F3, C1-F4) |
| 7 | ECS network/dataflow reviewed; no public agent endpoint | ✅ | C4 uses one-off tasks; no API or load balancer |
| 8 | Threat matrix and future executable tests approved | ⚠️ | Approved, but 5 of 9 threat tests depend on parts C2–C4 do not build (MCP client, inbox, lease); they are covered for the gateway by Gate B instead |
| 9 | No production/live AWS deployment claimed | ✅ | |

## 5. Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| C1-F1 | High (scope) | The C1 evidence path (CrewAI → MCP gateway → OPA → bank) is not implemented in C2–C4; specialists analyze fixtures. Gate C cannot demonstrate the agent-side denied-request, forged-role, SQL and OPA-outage tests. | Gate B already proves the gateway side live; record the agent-side tests as future work. Do not claim agents were tested against the live boundary. |
| C1-F2 | Medium | Incident API, SQS/DLQ, idempotent inbox and worker lease are designed but not built; C4 uses operator `run-task` | Duplicate-event and concurrent-worker tests have no target in Gate C |
| C1-F3 | Medium | Implemented state machine has 7 states vs. 11 designed; no `RETRY_WAIT` or retry budget | CrewAI timeouts and MCP outages cannot follow the designed retry path |
| C1-F4 | Medium | Approvals record an unverified reviewer string, not an identity-bound record (C1-007) | Acceptable only because C4 approves case closure, never remediation |
| C1-F5 | Medium | C1 §8 requires one correlation ID end to end; Gate B shows it breaks at the MCP proxy (B3-F5) | Fix via JSON-RPC `_meta` before any MCP integration (Q5) |
| C1-F6 | Low | S3 evidence archive and `EvidenceEnvelope` chain of custody are not in Gate C | Covered by Gate D1/D2 |
| C1-F7 | Low | Lesson from Gates A–B: every audit-producing entrypoint must configure logging, and the MCP SDK raises the root logger to INFO on import (A3-F1, B3-F3, B3-F4) | Check C2–C4 entrypoints for both during implementation |
| C1-F8 | Info | `directory.md` proposes `project04_secure_mcp/`; the repo uses `project04/project04_gate_cN/` | Cosmetic |

## 6. Outcome

Gate C1 architecture **accepted**, with persistence decided as a separate RDS instance. The main caveat is scope: C2–C4 implement the durable workflow and specialist contract but not the MCP evidence path, ingress, queueing or idempotency that C1 designs. Next: Gate C2 (Pydantic contracts and CrewAI specialists, local).
