# Project 04 Gate D1 Report — Correlated security evidence contracts

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-21 |
| Scope | Local only. Synthetic six-source trace; no AWS queries. |
| Repository baseline | `project04` branch at `114e023` |
| Result | All definition-of-done items met; the unkeyed chain's limits characterized (D1-F1 to D1-F4) |

## Results

| Suite | Result |
|---|---|
| `python -m pytest -q` (course) | **29 passed** |
| `python -m evidence.cli build` / `verify` | `D1 report: 6 records, 6 sources, final=5219f67b…`; `Sources authenticated: False`; `INTEGRITY OK` |
| `qa/features/d1_evidence_chain.feature` (student, `pytest-bdd`) | **17 passed**, including 4 `known_gap` characterizations |

## The six-source timeline

One incident (`e90f70bf-…`) and one correlation ID (`d8e56740-…`) bind all six records. Each record's SHA-256 covers its sequence number, the canonical JSON of the event and the previous record's digest (the first uses 64 zeros).

| # | Time | Source | Event | Outcome | Actor | prev → this |
|---|---|---|---|---|---|---|
| 1 | 12:00:00 | jwt | `token_verified` | allow | `agent.ledger-observer` | `00000000` → `72f41686` |
| 2 | 12:00:01 | opa | `account_denied` | deny | `agent.ledger-observer` | `72f41686` → `a6f9006d` |
| 3 | 12:00:02 | mcp | `tool_call_blocked` | deny | `agent.ledger-observer` | `a6f9006d` → `0b6984b8` |
| 4 | 12:00:03 | crewai | `specialist_report` | info | `agent.security-analyst` | `0b6984b8` → `2171dc7a` |
| 5 | 12:00:04 | langgraph | `awaiting_review` | info | `system.workflow` | `2171dc7a` → `ee0631aa` |
| 6 | 12:00:05 | aws | `ecs_task_observed` | info | `system.ecs` | `ee0631aa` → `5219f67b` |

**Story:** an agent with a valid token (authenticated) asked for an account outside its grant; OPA denied it (not authorized); the MCP call was blocked; the specialists reported; LangGraph paused for human review; ECS recorded the task. That is "authentication is not authorization", traced end to end.

**Compared with the live system:** the fixture is idealized. In B3 a policy denial stops at the proxy, so no separate MCP-server event exists for it, and the proxy's correlation ID does not reach the gateway backend or bank adapter (B3-F5: 0/3 matched). Real collection would need either that fix or time-window joins.

## Definition of done

| Item | Result | Evidence |
|---|---|---|
| Tests and CLI validation pass | ✅ | 29/29; build exit 0; `INTEGRITY OK` |
| The six-source timeline and correlation ID can be explained | ✅ | Above |
| Tamper tests fail verification as expected | ✅ | QA: editing a summary, flipping `deny`→`allow`, swapping two records, deleting a middle record, claiming `source_verified`, or changing the final hash all fail `verify` |
| At least one adversarially modified source/record is rejected | ✅ | QA: a foreign incident ID, duplicate event ID, naive timestamp, unknown source (`attacker`), extra field (`is_admin`) and SQL in `resource_ref` are rejected at build |
| Three missing provenance controls identified | ✅ | Below |

### Missing provenance controls (before production audit)

1. **Source authentication.** Nothing proves which service emitted a record; `source_verified` is a producer-set flag (D1-F4). Each emitter must sign its events with a service-specific key whose public half is pinned by the collector (Gate D2).
2. **External anchoring of the chain.** The SHA-256 chain is unkeyed, so whoever holds the events can rewrite and rebuild it (D1-F1) or drop trailing records (D1-F2). The final digest must be committed somewhere the holder cannot change: write-once storage (S3 Object Lock), a signed timestamp from a timestamping authority, or a digest published to an independent log at collection time.
3. **Authenticated collection and chain of custody.** The manifest does not record who collected it, from which log stream, with what IAM identity and when; `generated_at` is self-asserted. The collector must use authenticated reads (IAM-signed CloudWatch calls), record collector identity and source locations, and sign the manifest.

A fourth worth naming: **trusted time.** `observed_at` comes from each emitter's clock and determines record order.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| D1-F1 | High (for audit use) | **Evidence can be rewritten and the chain rebuilt.** Changing the OPA record from `deny` to `allow` and re-running `assemble` yields a manifest that verifies. The chain detects edits only by someone who cannot recompute it. | Expected for D1 (README); requires external anchoring and signatures (controls 1–2) |
| D1-F2 | Medium | **Truncation is undetectable.** Dropping the last two records and updating only `event_count`, `final_sha256` and `sources` verifies; no hash needs recomputing, because each record commits only to its predecessors | Anchor the final digest and expected count externally at collection time |
| D1-F3 | Medium | **Redaction misses common credential shapes.** `Bearer …` is redacted, but a bare JWT (`eyJ…`) and an AWS access key ID (`AKIA…`) pass through unchanged (README: "best-effort, not DLP") | Add patterns for JWTs and AWS key IDs; better, reject records whose summaries match credential shapes |
| D1-F4 | Medium | **Producers self-declare verification.** Setting `source_verified: true` on every input makes the manifest report `all_sources_verified: true` (the C2-F2 pattern) | The collector, not the producer, must set verification after checking a signature (Gate D2) |
| D1-F5 | Low | `verify` checks chain consistency but not the assembly invariants (time ordering, single incident and correlation are re-checked by the model, but not order) | Re-check ordering in `verify` |
| D1-F6 | Info | The fixture's correlation chain is idealized compared with live B3 behavior (B3-F5) | Note when mapping live sources in D2 |

## Declarations

- [x] Synthetic data only; no AWS queries, no live sources.
- [x] No course files modified; student additions are in `module3/project04/qa/` (`d1_harness.py`, feature, steps).
- [x] The integrity result is not presented as source authentication or audit admissibility.
