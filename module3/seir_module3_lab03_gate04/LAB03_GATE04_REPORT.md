# SEIR Foundations — Module 3 Lab 03 — Gate 04 Monitoring Report
## Read-only agentic monitoring with LangGraph + PostgreSQL

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-06 |
| Scope | Local only (Docker Compose project `seir-m3-lab03`, fresh volume `seir-m3-lab03_pgdata`). The AWS monitor task is an instructor extension and was not deployed. No AWS resources were created. |
| Data | Synthetic accounts 1001 / 1002 only |

### Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.2.1 on Apple Silicon (`arm64`), Docker 29.9.3 |
| App and monitor image | `seir-m3-lab03-api` / `seir-m3-lab03-monitor` (same Dockerfile, `python:3.12-slim-bookworm`), now with `langgraph==1.0.5` and the `monitor/` and `tests/` folders |
| PostgreSQL | `postgres:16-bookworm` |
| `.env` | two independent random passwords (`openssl rand -hex 24`, 48 alphanumeric characters each) for `POSTGRES_PASSWORD` and `MONITOR_PASSWORD`, mode 600, git-ignored. They were exported only inside a subshell for provisioning, so they did not persist in the terminal. |

## 1. Baseline evidence

| Item | Evidence |
|---|---|
| Docker Compose service state | `db` Healthy, `api` Started (`127.0.0.1:8080`). `monitor` is defined under the `monitor` profile, runs only as a one-off `docker compose run`, publishes no ports, and has `read_only: true` and `no-new-privileges`. |
| Gates 01–03 regression | `verify.sh`: `PASS: COBOL interest, Postgres readiness, persisted transfer, replay idempotency and balance conservation`. Transfer `3a69001e-5139-418b-a134-282c9a89e80f`, balances 998.75 / 501.25 |
| Selected PostgreSQL DB user | `seir_monitor`. It was provisioned once by `scripts/gate04_provision_local.sh` using the app's admin DSN: `Provisioned SELECT-only seir_monitor role; no credentials printed`. The role has `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION`, `SELECT` on `accounts`, `transfers` and `ledger_entries` only, and `default_transaction_read_only = on` |
| Read-only privilege verification | `scripts/gate04_verify_readonly.sh` → `"role_is_readonly": true`, exit 0 (output below) |
| Number of transfers scanned | 1 (first scan), then 2 and 4 |

```json
{"privileges": [
  {"table": "accounts",       "user": "seir_monitor", "select": true, "insert": false, "update": false, "delete": false},
  {"table": "transfers",      "user": "seir_monitor", "select": true, "insert": false, "update": false, "delete": false},
  {"table": "ledger_entries", "user": "seir_monitor", "select": true, "insert": false, "update": false, "delete": false}],
 "role_is_readonly": true}
```

The first `verify_readonly` run, which also built the `monitor` image, printed nothing to stdout, so `json.tool` reported `Expecting value`. Rerun on its own, it returned the result above with exit 0, and the problem did not recur.

## 2. Agent workflow

`monitor/graph.py` compiles a LangGraph `StateGraph` with three nodes in a fixed linear order: `EvidenceCollector → AnomalyAnalyst → GuardianSupervisor → END`. There are no conditional edges, no tools and no LLM. The rules are deterministic, so the same evidence always produces the same verdict.

| Node | What it can access | What it does |
|---|---|---|
| **EvidenceCollector** (`collect_node` → `monitor/reader.py`) | **The only node that touches the database.** It connects as `seir_monitor` and refuses any other user: there is no fallback to the app's credentials. It runs inside a transaction it sets to `READ ONLY` with `statement_timeout = 5000`. | Runs 5 `SELECT`s: the count of transfers in the window; transfers of at least $500 in the window; source accounts with at least 4 transfers in the window; transfers whose ledger entries do not sum to 0 (all time); and transfers without exactly 2 ledger entries (all time). Each result is limited to 100 rows. |
| **AnomalyAnalyst** (`analyze_node` → `core.analyze`) | Only the evidence dictionary in graph state. No database or network access. | Maps the evidence to findings. `HIGH_VALUE_TRANSFER` and `HIGH_VELOCITY_SOURCE` are severity medium; `UNBALANCED_LEDGER` and `MISSING_LEDGER_ENTRIES` are severity critical. |
| **GuardianSupervisor** (`supervise_node` → `core.supervisor`) | Only the findings. | Chooses the verdict: `ESCALATE_TO_HUMAN` if any finding is critical, `REVIEW_RECOMMENDED` if there are other findings, otherwise `NO_FINDINGS`. It emits *recommendations* (`ANALYST_REVIEW`, `PAGE_LEDGER_OWNER`) as text. It has no capability to act on them. |

The CLI (`monitor/cli.py`) prints one JSON object to stdout for CloudWatch-style collection, with `actions_executed` hard-coded to `[]`. On any exception it fails closed, printing `monitor_failure` with the exception type only and exiting with code 2.

## 3. Findings

| Run ID | UTC | Transfers scanned | Rule | Evidence (synthetic only) | Severity | Verdict / recommendation |
|---|---|---|---|---|---|---|
| `dd4e22e0-30d6-40e2-b73d-e0cfed161671` | 23:46:40 | 1 | none | — | — | `NO_FINDINGS` / none |
| `96e7a89c-08eb-4cf1-9b95-4712288e3792` | 23:48:56 | 2 | `HIGH_VALUE_TRANSFER` | transfer `2c150445-915a-4d63-879b-c26ce144a310`, `amount_cents: 50000` | medium | `REVIEW_RECOMMENDED` / `ANALYST_REVIEW` |
| `eddc27fe-2d27-4199-972a-b1681f773902` | 23:49:12 | 4 | `HIGH_VALUE_TRANSFER` | same transfer `2c150445…`, 50000 | medium | `REVIEW_RECOMMENDED` / `ANALYST_REVIEW` |
| `eddc27fe-2d27-4199-972a-b1681f773902` | 23:49:12 | 4 | `HIGH_VELOCITY_SOURCE` | account 1001, `transfer_count: 4` | medium | (same run) |

**How the alerts were triggered** (all through the normal transfer API, with fresh UUIDs from `uuidgen`):

| Transfer | Amount | From → to | Purpose |
|---|---|---|---|
| `3a69001e-5139-418b-a134-282c9a89e80f` | $1.25 | 1001 → 1002 | `verify.sh` regression (counted toward velocity) |
| `2c150445-915a-4d63-879b-c26ce144a310` | **$500.00** | 1001 → 1002 | exactly at the `HIGH_VALUE_TRANSFER` threshold (`>=` 50000 cents) |
| `2cb11ea4-6b1a-4e06-8fc9-03d22c407719` | $1.00 | 1001 → 1002 | velocity 3 of 4 |
| `c784bc66-9822-48c4-b6d5-16acfb0732ee` | $1.00 | 1001 → 1002 | velocity 4 of 4 → `HIGH_VELOCITY_SOURCE` |

Final balances: 1001 = **496.75**, 1002 = **1003.25**, total 1500.00 (150000 cents, unchanged).

The critical rules (`UNBALANCED_LEDGER`, `MISSING_LEDGER_ENTRIES` → `ESCALATE_TO_HUMAN` + `PAGE_LEDGER_OWNER`) were **not** triggered against the live ledger, because the README forbids corrupting it on purpose. They are covered by the unit tests `test_invariant_escalates` and `test_missing_entry_escalates`, which use mocked imbalance evidence. All scans against the real ledger found zero integrity findings.

## 4. Integrity and safety

### `actions_executed` is empty
`"actions_executed": []` appeared in all three scans. This holds by construction: `cli.py` writes the literal `[]`, no node has a write path, and `test_report_never_executes_actions` and `test_nodes_execute_and_never_mutate` assert it.

### The role cannot INSERT, UPDATE or DELETE
In addition to the privilege inspection above, each write was actually attempted as `seir_monitor` (`docker compose exec -T db psql -U seir_monitor -d seir_lab03`). Every statement failed or was rolled back:

| Attempt | Result | Which control stopped it |
|---|---|---|
| `SELECT current_user, current_setting('default_transaction_read_only')` | `seir_monitor`, `on`; `SELECT count(*) FROM transfers` = 4 | (read access works) |
| `BEGIN; INSERT INTO accounts …` | `ERROR: cannot execute INSERT in a read-only transaction` | **Layer 1:** the role's read-only transaction default |
| `BEGIN READ WRITE; INSERT INTO accounts …` | `ERROR: permission denied for table accounts` | **Layer 2:** no `INSERT` grant |
| `BEGIN READ WRITE; UPDATE accounts SET balance_cents = balance_cents + 1 …` | `ERROR: permission denied for table accounts` | Layer 2 |
| `BEGIN READ WRITE; DELETE FROM ledger_entries …` | `ERROR: permission denied for table ledger_entries` | Layer 2 |
| `SET ROLE seir_app` | `ERROR: permission denied to set role "seir_app"` | not a member of the app role |
| `BEGIN READ WRITE; CREATE TABLE public.monitor_probe …` | `ERROR: permission denied for schema public` | PostgreSQL 15+ removed default `CREATE` on `public` |
| Account 1001 afterwards | `496.75`, unchanged | |

**Why both layers matter:** `default_transaction_read_only` is a *session default*. Any client can override it with `BEGIN READ WRITE` or `SET`, as Layer 2 shows. It protects against accidents, not against a compromised or misbehaving client. The real boundary is the **absence of the GRANT**. It held even after the read-only default was bypassed, and only an admin role can change it. The reader adds a third, per-transaction `SET TRANSACTION READ ONLY`, which is likewise a guardrail rather than a security control.

(Local note: `psql` inside the `db` container authenticates over the Unix socket with `trust`, so no password was needed for this test. The monitor container itself authenticated over the Compose network with `MONITOR_PASSWORD`.)

### Why suspicious activity alone does not prove fraud
The rules measure *shape*, not *intent*. A $500 transfer and four transfers from one account in a day are exactly what this exercise did on purpose, and both are normal for real customers: rent, payroll sweeps, a user moving money between their own checking and savings, as here. The thresholds are arbitrary classroom constants with no knowledge of each customer's history, account type, counterparties or authentication context. So the output is evidence for a human, not a judgement. The code reflects this: the verdict is `REVIEW_RECOMMENDED`, and the recommendation reads "Review synthetic transfer patterns before drawing conclusions." Treating a finding as fraud could freeze legitimate funds or trigger reports wrongly. Only an analyst with context, and the customer's side of the story, can tell unusual from wrong. The critical integrity rules are a different category: an unbalanced double-entry ledger is a **system** defect whatever the intent, which is why those rules escalate rather than ask for review.

### How to preserve human approval and case audit history
- **Separate detection from action.** Keep the monitor's identity unable to write the ledger, as here. Any remediation (reversal, account hold) should be a separate, authenticated workflow that a named human approves, ideally with a second approver for money movement, executed by a different service identity.
- **Turn findings into cases.** Write each finding to an append-only case store, owned by a different role from both the monitor and the app, keyed by `rule` + subject (`transfer_id` / `account_id`). Repeat scans then update one case instead of re-alerting; see Observation 1.
- **Record every decision.** Store who reviewed it, when, what they decided, why, and which `run_id`s and evidence they saw. Append rows rather than editing them, and keep the monitor's JSON output (with `run_id` and `generated_at`) in CloudWatch Logs with retention set, so the evidence behind each decision can be reproduced later.
- **Keep the LLM behind the same gate** if one is added later. It may only draft a summary attached to the case; it gets no tools and no credentials, and a human signs off.

## Unit tests

| Command | Result |
|---|---|
| `docker compose run --rm --no-deps api python -m unittest discover -s tests -p 'test_gate04*.py' -v` | **9 tests OK**: graph executes without mutation; reader rejects an invalid window and refuses non-monitor credentials; rules for high value, velocity, imbalance escalation, missing entries, no findings, and no actions executed |
| `docker compose run --rm --no-deps api python -m unittest discover -s tests` (full suite, in the runtime image) | **27 tests OK** (18 from Gates 01–03 + 9 from Gate 04) |

## Observations

1. **Findings repeat on every run.** The monitor keeps no state between runs and rescans the whole window each time, so the $500 transfer reappeared in run `eddc27fe…` and will keep reappearing for 24 hours. That is acceptable for a one-off CLI, but scheduled every 5 minutes it would raise the same alert about 288 times. It needs the case and deduplication store described above.
2. **Thresholds are defined twice.** `core.py` defines `THRESHOLD_CENTS = 50_000` and `VELOCITY_COUNT = 4`, but `reader.py` hard-codes the same values in SQL (`amount_cents >= 50000`, `HAVING count(*) >= 4`). If someone lowers `THRESHOLD_CENTS` to $100, transfers of $100–$499 are filtered out in SQL before the analyst sees them, so the change silently has no effect, and the unit tests would not catch it because they mock the reader. Fix: pass the constants into the queries as parameters.
3. **Integrity checks are not windowed.** The unbalanced-ledger and missing-entry queries scan the whole ledger on every run, which is correct for integrity but grows with ledger size; `statement_timeout = 5000` is the only bound. At scale, these should use incremental checks or a materialized reconciliation.
4. **Velocity counts every source transfer, including the `verify.sh` regression transfer.** Replays never count, because the `transfers` primary key stores one row per UUID. This is the same idempotency guarantee from Gate 03, now protecting the monitor from double-counting.
5. **No LLM, by design.** "Agentic" here means a stateful multi-role workflow, not model reasoning. That keeps verdicts reproducible and testable. LangGraph also emits a `LangChainPendingDeprecationWarning` on stderr, which is harmless and does not affect the JSON on stdout.
6. **Correction to a prediction:** I expected the full unit suite to fail in the runtime image because `httpx` (needed by FastAPI's `TestClient`) is only in `requirements-dev.txt`. It passed, because `langgraph`'s own dependencies install `httpx`. The dev-requirements workaround was run but was not needed.

## 5. Final all-gates checklist (`FINAL_ALL_GATES_CHECKLIST.md`)

| Gate | Item | Status | Evidence |
|---|---|---|---|
| 01 | Compose creates synthetic DB and app; schema creates the 3 tables | ✅ | `LAB03_GATE01_REPORT.md` (first-boot `initdb` log) |
| 01 | Stable balances after container restart | ✅ | Gate 01 `restart api` → 973.75 |
| 01 | Transfers are atomic and idempotent | ✅ | Gate 01 replay / 409 / rollback tests |
| 02 | Private, encrypted RDS; credentials injected from Secrets Manager | ✅ | `LAB03_GATE02_REPORT.md` §3 |
| 02 | ECS 2 tasks, ALB health verified | ✅ | §6, `verify_aws.sh` PASS |
| 02 | One-off migration task (not on app boot) | ✅ | §5, exit 0 |
| 02 | RDS state survives ECS task replacement | ✅ | §7, balances unchanged |
| 02 | Costly resources removed | ✅ | Cleanup 22:06Z, sweep clean |
| 03 | Concurrency preserves total cents | ✅ | `LAB03_GATE03_REPORT.md`, 150000 |
| 03 | Same UUID posts once | ✅ | 1 posted + 11 replays |
| 03 | Insufficient funds rolls back | ✅ | 409, then the same UUID was accepted |
| 03 | Local outage → DB 503; data survives | ✅ | `/db/ready` 503 → 200, balances unchanged |
| 03 | No RDS deletion in recovery exercises | ✅ | Part D (RDS reboot) deferred; `scripts/gate03_partd.sh` prepared |
| 04 | Dedicated SELECT-only `seir_monitor` credentials | ✅ | §1, §4 |
| 04 | No unauthenticated monitoring HTTP endpoints | ✅ | The monitor has no listener and no published port; the API exposes no monitoring route |
| 04 | LangGraph Collector → Analyst → Supervisor executes | ✅ | §2, 3 runs, `test_nodes_execute_and_never_mutate` |
| 04 | High-value and high-velocity anomalies reported | ✅ | §3 |
| 04 | Any ledger imbalance escalates to human | ✅ (unit tests) | `test_invariant_escalates`, `test_missing_entry_escalates`; not injected into the live ledger, by rule |
| 04 | `actions_executed` always empty | ✅ | §4 |
| 04 | Synthetic data; findings not treated as fraud verdicts | ✅ | §4 |
| 04 | Local and (if configured) AWS telemetry | ✅ local / n/a AWS | The AWS monitor task is an instructor extension, not configured |

## 6. Sign-off checks

- [x] No real customer data used (synthetic accounts 1001 / 1002 only)
- [x] All evidence collected without exposing credentials (passwords never printed; exported only in a subshell; provisioning output prints none)
- [x] Tests pass (9 Gate 04, 27 full suite)
- [x] Local containers stopped; RDS lab cleaned up where authorized: local `down -v` at 2026-12-06T23:53:59Z; no RDS exists (Gate 02 stack deleted 2026-12-06T22:06Z)

## Cleanup

| Field | Value |
|---|---|
| Local Compose | `docker compose --profile monitor down -v` at 2026-12-06T23:53:59Z. Containers `api-1` and `db-1`, volume `seir-m3-lab03_pgdata` and network `seir-m3-lab03_backend` were removed; no `seir` volumes or containers remain (the one-off monitor containers were already removed by `run --rm`). The synthetic ledger was deliberately deleted after the evidence was recorded. `.env` kept locally (git-ignored). |
| AWS | Nothing deployed for Gate 04. `infra/gate02.yaml` in this folder still pins the retired `EngineVersion: '16.10'`; it would need the same `16.16` fix before any AWS use. |
