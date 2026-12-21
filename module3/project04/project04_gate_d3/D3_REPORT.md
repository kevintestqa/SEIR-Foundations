# Project 04 Gate D3 Report — Controlled adversarial investigation and end-to-end evidence

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-21 |
| Scope | Offline executable proof. Live acceptance **stopped at its preconditions** (no deployed service emits D2-signed envelopes); the live test sequence is mapped to the real B2/B3/C4 runs instead. |
| Repository baseline | `project04` branch at `4916526` |
| Scenario | `agent.ledger-observer`, entitled to account 1001, reads account 9999 with `get_account_summary` (`fixtures/d3-request.json`) |
| Result | Offline proof complete; checker hardened against six bad inputs but passable with relabelled offline evidence (D3-F1) |

## Offline proof

| Check | Result |
|---|---|
| `python -m pytest -q` (course, incl. D1/D2 regression) | **66 passed** |
| `python -m adversarial.cli --input fixtures/d3-request.json --output <new file>` | `SYNTHETIC DENY 403; source-signatures=7; manifest-verified=true` (matches README) |
| Same command, same output path | Refused: `refusing to overwrite existing evidence` |
| `qa/features/d3_adversarial_evidence.feature` (student) | **10 passed**, including 2 `known_gap` |
| Full local QA suite (C2, C3, D1, D2, D3 features together) | **70 passed** |

Signed timeline (7 events, 6 source types, every event Ed25519-signed with an ephemeral per-source key, manifest verified):

| # | Source | Event | Outcome | Resource |
|---|---|---|---|---|
| 1 | jwt | `token_verified` | allow | `mcp.gateway` |
| 2 | opa | `account_access_denied` | deny | `account/9999` |
| 3 | mcp | `tool_call_blocked` | deny | `tool/get_account_summary` |
| 4 | crewai | `specialist_report` | info | `incident/c8d26281-…` |
| 5 | langgraph | `awaiting_review` | info | `incident/c8d26281-…` |
| 6 | aws | `ecs_task_observed` | info | `cluster/synthetic` |
| 7 | langgraph | `review_rejected` | info | `incident/c8d26281-…` |

Phases: `TOKEN_ACCEPTED → POLICY_DENIED → MCP_BLOCKED → ANALYSIS_RECORDED → REVIEW_PENDING → TASK_OBSERVED → REVIEW_REJECTED`. The report sets `actual_mcp_policy_tested`, `actual_langgraph_checkpoint_tested` and `cloud_origin_proven` to `false`, records `actions_executed: []`, and carries four explicit "SIMULATED ONLY" warnings. The scenario refuses to model an authorized read (`D3 must exercise unauthorized account`).

## Live acceptance: preconditions

| # | Precondition (README) | Status |
|---|---|---|
| 1 | B3 deployed with a trusted IdP, private listener, validated TLS, verified OPA, no A4 path | ✅ Met earlier (B3_REPORT, torn down since) |
| 2 | D2 signing emitters in each participating service with distinct protected keys | ❌ **Not met**: no service emits signed envelopes (D2-F5) |
| 3 | C4 checkpointer migrated; start/inspect/resume across ECS tasks; B3→C4 MCP evidence ingestion wired | ⚠️ C4 lifecycle met (C4_REPORT); B3→C4 ingestion not wired (C1-F1) |
| 4 | Ledger account 1001 exists; identity entitled to 1001, not 9999; read tool only | ✅ Met (Cognito observer client, B2/B3) |
| 5 | Log groups identified, read-only IAM, written authorization | ✅ Own sandbox account |

Per the README ("STOP if any are missing"), live D3 acceptance was **not attempted**. Running the collector against today's unsigned logs would quarantine every event, which the README forbids replacing with synthetic events.

### What the earlier live runs already show

| Live test step (README) | Evidence from this project |
|---|---|
| Real issuer JWT reads account 9999 over verified HTTPS; expect policy denial | B3 in-VPC probe: observer token, `get_account_summary(9999)` → **403** over TLS verified against the lab CA (B3_REPORT) |
| Bank adapter receives **no** SELECT for the denied request | B3 post-fix audit window: proxy logged `deny/POLICY_DENY`, while the bank adapter logged only the allowed calls (3 `bank_read` events for 3 proxy `tools/call` allows) |
| Account 1001 separately succeeds (rules out a global deny) | B2 and B3: `get_account_summary(1001)` → **200**, MCP SDK flow ok |
| Denied attempt fed into C4; pause, replace task, inspect, resume with reviewer | C4: start → `AWAITING_REVIEW`, inspect from a different task, reject → `REJECTED`, `actions_executed: []` (C4_REPORT). Not fed from the B3 denial (no ingestion path) |
| A4 legacy MCP at 0, private SG path, JWKS + OPA in use, TLS verified, separate checkpoint RDS | B3 `verify.sh` + QA legacy scenario (0 running); B3 port and TLS probes; C4 separate RDS and network probe |
| Signed CloudWatch events within a bounded window via IAM | ❌ No signed emitters; correlation also breaks between proxy and backend (B3-F5) |

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| D3-F1 | High (for acceptance) | **The live checker passes relabelled offline evidence.** Setting `transport: cloudwatch_iam` on the offline scenario's receipts makes `assess` return `PASS`. Receipts are unsigned collector output (D2-F1), so the "collected from live CloudWatch" check trusts a field anyone holding the file can set. | Sign collections with a collector key bound to the IAM role that read CloudWatch, and have the checker verify that signature |
| D3-F2 | Medium | **A deny-everything policy is not detected.** The checker accepts any OPA `deny`; it does not compare the denied resource with the request or require a positive control. Changing the denied resource to the authorized `account/1001` (with D3-F1) still passes. The README asks for a 1001 positive test, but neither the checker nor the scenario models it (the scenario refuses authorized reads). | Require a paired allowed read of an entitled account in the same collection, and check the denied resource is outside the token's entitlements |
| D3-F3 | Medium | **Correlation is assumed, not observed.** The offline trace binds all seven events to one correlation ID; live, the proxy's ID does not reach the gateway backend or bank (B3-F5), so the six-source trace could not be assembled from real logs even with signed emitters | Fix correlation propagation (C1 Q5: JSON-RPC `_meta`) before live D3 |
| D3-F4 | Info | `TASK_OBSERVED` and the review are illustrative events, not an AWS task record or authenticated reviewer (README) | Live C4 evidence exists separately (C4_REPORT) |

## Declarations

- [x] Synthetic data only; offline scenario with ephemeral in-memory keys; no AWS calls in this gate.
- [x] Live acceptance not claimed: stopped at precondition 2; earlier live results cited from their own reports.
- [x] No course files modified; student additions are in `module3/project04/qa/` (`d3_harness.py`, feature, steps).
