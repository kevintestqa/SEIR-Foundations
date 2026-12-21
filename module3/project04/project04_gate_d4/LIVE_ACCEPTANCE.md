# Live acceptance register — instructor verification only

Status values: **PENDING**, **OBSERVED**, **FAILED**, **NOT_APPLICABLE** with rationale. **BLOCKER** marks a missing precondition.

Completed by Kevin Willocks on 2026-12-21 from live runs in the student's own sandbox (`4615…7802`, us-east-1). **OBSERVED** means the student ran and recorded the check against deployed AWS resources; it still requires instructor review. Sanitized artifacts are in `external_evidence/` (hashes recomputed by `python -m capstone`).

| Required proof | Status | Independent observation preserved |
|---|---|---|
| B3 IdP auth | OBSERVED | Cognito issuer and JWKS; real M2M tokens accepted, wrong audience / tampered / `alg=none` / missing rejected 401 in ECS (B3_REPORT; `d4-01-identity-cognito-b2-b3.json`). Required verifier change: `nbf` optional (B2-F1). |
| OPA and MCP denial | OBSERVED | Account 1001 allowed (200), 9999 denied (403) in-VPC; OPA outage fails closed (503, local B2); no bank call for denials (`d4-02-account-scope-b3.json`). Policy version not recorded in audit events (B1-F5). |
| MCP original path retired | OBSERVED | A4 MCP desired 0 / running 0 after `retire_legacy_a4.sh`; `verify.sh` passed; port 8001 blocked from ClientSG (`d4-03-…json`) |
| Source instrumentation | BLOCKER | No service emits D2-signed envelopes; no protected per-component signing keys or enrolled registry (D2-F5) |
| AWS CloudWatch trace | OBSERVED (partial) | B3 proxy, gateway and bank audit events in CloudWatch with zero secret hits; gateway→bank correlation 3/3, proxy→backend 0/3 (B3-F5); unsigned (`d4-04-…json`) |
| Transport TLS | OBSERVED (partial) | Client→proxy: valid chain and hostname verified, untrusted CA and wrong hostname rejected. Gateway→bank: positive only (calls succeed with pinned CA); no negative test on that hop (`d4-07-…json`) |
| CrewAI findings | PENDING | Only deterministic specialists on synthetic fixtures; no Pydantic report from real evidence; live CrewAI not run |
| LangGraph ECS recovery | OBSERVED | Start, inspect and resume in separate ECS tasks on the same thread; rejection recorded once; terminal resume and duplicate start refused (`d4-06-…json`). Review bypass via graph found (C4-F1). |
| Human review identity | FAILED | Reviewer is an asserted label; not bound to an authenticated principal (C3-F5, C4-F3) |
| Ledger unchanged | OBSERVED | Balances 982.25 / 517.75 identical before and after task replacement; transfer count unchanged across MCP runs (`d4-08-…json`) |
| Financial privilege boundaries | OBSERVED | `seir_bank_reader` SELECT on `accounts`/`transfers` only, writes denied (42501); gateway and C4 tasks cannot reach the ledger RDS (`d4-08`, `d4-07`) |
| Independent evidence anchor | BLOCKER | No external anchoring of manifest digests; collector output unsigned (D1-F1, D2-F1, D3-F1) |

## Signoff requirements
Reviewer signs only after reviewing artifacts outside this report, with tested provenance. The report builder is deliberately incapable of upgrading an artifact to automatic compliance PASS. If key preconditions B3/C4 signing or integration are absent, document a **BLOCKER** and do not manufacture replacement logs. Real AWS deployment was not performed when this package was authored; the student performed the live runs referenced above.

- Reviewer principal: ______________________
- Review date: ______________________
