# Final technical assessment — SEIR Project 04

Author: Kevin Willocks · Date: 2026-12-21 · Branch: `project04` (kevintestqa/SEIR-Foundations)

## Executive summary
This synthetic banking security project couples OAuth/OIDC identity, MCP constrained tools, OPA per-account policy, CrewAI investigative specialists, LangGraph incident checkpoints, and evidence verification. Unlike the template baseline, the gateway, identity and workflow layers were **deployed and tested live** in the student's AWS sandbox (A4, B3, C4) with real Amazon Cognito tokens, and every gate has a written report. The offline D3 scenario (agent entitled to account 1001 requesting 9999) matches what was observed live: authenticated, then denied by policy, with no bank call and no ledger change.

Assessment verdict: **EXTERNAL_REVIEW_REQUIRED** (`python -m capstone` with 7 sanitized live artifacts; 1 control without live evidence). This is not a compliance determination.

## Scope and boundaries
Banking ledger is authoritative and write-restricted; analysis never directly writes to PostgreSQL. Workflow checkpoints use a separately permissioned database (separate RDS instance). The authorization gateway's original A4 listener was retired before B3 sign-off. The legacy Lab 03 public HTTP ALB remains a separate surface and is out of scope.

## Scenario
- Identity: `agent.ledger-observer` (offline) / Cognito client `seir-b-observer` (live)
- Intended allowed account: `1001`; attempted unauthorized account: `9999`
- Requested tool: `get_account_summary`
- Modeled outcome: deny 403; **observed live in B3: 403**; financial actions: none

## Observations / findings
1. [LOCAL — VERIFIED] Offline evidence manifest hash verifies and signatures are checked against ephemeral demo keys (D1–D3; 71/71 tests in D4).
2. [LIVE — OBSERVED] Real Cognito token issuance and OPA enforcement: allowed 1001, denied 9999, rejected wrong-audience/tampered/unsigned tokens, fail-closed on OPA outage (B2, B3).
3. [NOT LIVE VERIFIED] End-to-end source signing: no service emits D2-signed envelopes; live correlation breaks between proxy and backend (B3-F5).
4. [LIVE — OBSERVED] LangGraph PostgreSQL checkpoint lifecycle across separate ECS tasks (C4). **High finding:** a paused HIGH case can be closed without review by restarting it through the graph with the runtime credential (C3-F1, reproduced in AWS as C4-F1).
5. [LIVE — OBSERVED] No ledger mutation: balances unchanged across task replacement; reader role SELECT-only (A2, A4).

## Control coverage
Eight illustrative objectives are detailed in `CONTROL_MATRIX.md`. Seven have sanitized live artifacts awaiting review (`external_evidence/index.json`); D4-05 (specialist report on a genuine incident) has none, because the MCP evidence path into the agents was never built (C1-F1). A local, synthetic trace is not a normative NIST, CIS or OWASP compliance determination.

## Residual risks
- **Human review can be bypassed** by anyone able to invoke the workflow graph with the runtime credential (C4-F1); reviewer identity is unauthenticated.
- **Evidence is not anchored or signed end to end:** unkeyed chains can be rebuilt (D1-F1), collector output is unsigned (D2-F1), and the live checker passes relabelled offline evidence (D3-F1).
- **Client-controlled severity and provenance flags** can suppress review (C2-F1/F2).
- **Correlation breaks at the MCP proxy** (B3-F5), so a six-source live trace cannot be assembled.
- Shared static service token gateway→bank (B1-F2); no rate limiting anywhere (B1-F4); legacy public Lab 03 endpoints.

## Recommended next actions
1. Enforce single-start and review requirements inside the LangGraph graph and database; restrict `RunTask` overrides (C4-F1).
2. Propagate the correlation ID through MCP request metadata (`_meta`) (B3-F5).
3. Deploy D2 signing emitters per service; sign collector output; anchor final digests in write-once storage (D1–D3 findings).
4. Bind approvals to OIDC identity; add a severity floor for security event types (C2-F1, C3-F2).
5. Build the MCP evidence path from the gateway into the specialists (C1-F1) and run D3 live.

## Reviewer signoff
- Reviewer principal: PENDING
- Assessment date: PENDING
- Evidence references: gate reports A1–D4 under `module3/project04/`, `external_evidence/` (7 artifacts), `evidence_output/d4-with-artifacts.json` (regenerate locally)
- Final verdict: **EXTERNAL_REVIEW_REQUIRED — live-observed in part, not production verified**
