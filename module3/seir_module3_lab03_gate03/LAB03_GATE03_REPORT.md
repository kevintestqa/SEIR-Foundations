# SEIR Module 3 Lab 03 — Gate 03 Incident Report
## Concurrent transactions, failure injection and durable recovery

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Sandbox account (redacted) | `4615…7802` (not used for Parts A–C, which were local only) |
| Date (UTC) | 2026-12-06 |
| Scope | Parts A–C local (Docker Compose, project `seir-m3-lab03`, fresh volume `seir-m3-lab03_pgdata`). Part D (optional RDS reboot) not performed; see Experiment 3. |

### Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.2.1 on Apple Silicon (`arm64`) |
| System Python (`python3`) | 3.15.2 (Homebrew) |
| Python for unit tests and the stress script | 3.12.15 in the virtual environment `~/.venvs/seir-lab02`, used instead of the README's `.venv` because the pinned `pydantic-core` has no 3.15 wheel |
| Docker | 29.9.3 |
| PostgreSQL | `postgres:16-bookworm` |
| Unit tests | `python -m unittest discover -s tests -v`: **18 tests, OK** (Gate 02's 15 plus 3 Gate 03 money-contract tests) |
| `.env` | new random password (`openssl rand -hex 24`), mode 600, git-ignored |

## Baseline

| Field | Value |
|---|---|
| Seed state (fresh volume) | 1001 = 100000 cents, 1002 = 50000 cents, total **150000** cents |
| After `verify.sh` (one $1.25 transfer, `cd327ac9-0257-40b5-ac61-de2b5a3f7359`) | 1001 = **99875**, 1002 = **50125**, total 150000 |
| ECS desired/running, ALB health | n/a (local Compose run) |
| RDS status | n/a (no AWS stack running) |
| Compose | `db` Up (healthy), `api` Up on `127.0.0.1:8080` |

The balance reads taken immediately after `docker compose up` returned no output because uvicorn was not yet listening ("Up Less than a second"). The seed values come from the brand-new volume and `db/001_schema.sql`; `verify.sh` then confirmed the database-backed state.

## Experiment 1 — Concurrent transactions

`python3 scripts/gate03_stress.py --base http://127.0.0.1:8080 --workers 8 --ack-synthetic`

```text
BASELINE {1001: 99875, 1002: 50125}
PASS concurrent unique operations: 20 accepted, balances returned to baseline
PASS idempotency: 1 posted + 11 replays, $1.25 transferred exactly once
PASS conflicting idempotency payload: HTTP 409, zero state change
PASS rejection rollback: same id subsequently accepted, no phantom transfer
FINAL {1001: 99850, 1002: 50150}
PASS Gate 03 API stress and conservation checks
```

| Field | Result |
|---|---|
| Workers | 8 |
| 20 unique transfers ($1.00 each, alternating 1001→1002 and 1002→1001) | 20 × HTTP 200 `POSTED`, `replayed:false`. Balances returned exactly to baseline, with no deadlock |
| 12 duplicate-key attempts (same UUID, $1.25, submitted concurrently) | 12 × HTTP 200 `POSTED` |
| Exactly one new posting | **Yes**: 1 `replayed:false`, 11 `replayed:true`. $1.25 moved once |
| Conflict (same UUID, $2.50) | **HTTP 409**, balances unchanged |
| Insufficient funds ($999,999.99 from 1002) | **HTTP 409**, balances unchanged. The **same UUID** with $1.00 was then accepted as a new transfer (`replayed:false`), which proves the rejected attempt's `transfers` row was rolled back |
| Before → after | 99875 / 50125 → **99850 / 50150** (net −25 cents for 1001: −$1.25 + $1.00), total 150000 |

## Experiment 2 — PostgreSQL interruption

**Run 1: course script** (`ACK_LOCAL_OUTAGE=yes bash scripts/gate03_outage_local.sh`, started 2026-12-06T23:35:19Z)

```text
Before outage:
{"account_id":1001,"display_name":"Synthetic Checking","currency":"USD","balance":"998.50"}
PostgreSQL stopped (volume retained); expect HTTP 503 /db/ready.
During outage: /db/ready = 503, /health = 200
Postgres restored, /db/ready=200
{"account_id":1001,"display_name":"Synthetic Checking","currency":"USD","balance":"998.50"}
```

The whole stop → 503 → start → 200 cycle finished within the same second (the timestamps before and after the script were both `23:35:19Z`).

**Run 2: manual capture of all four endpoints.** The course script does not check `/ready`.

| Field | Value |
|---|---|
| DB stopped at | 2026-12-06T23:37:22Z (`docker compose stop db`, 0.1 s) |
| `/health` (process liveness) | **200** |
| `/ready` (COBOL readiness) | **200** |
| `/db/ready` (PostgreSQL readiness) | **503** |
| `/v1/accounts/1001` (DB-backed read) | **503** |
| DB started at | 2026-12-06T23:37:23Z |
| `/db/ready` after restoration | **200** at 2026-12-06T23:37:23Z (first poll) |
| Balances after restoration | 1001 = **998.50**, 1002 = **501.50**, unchanged |

**Errors and logs captured:** `docker compose logs api` shows the 503s as structured `http_request` events (`/db/ready` 503 in 9.4 ms; `/v1/accounts/1001` 503 in 6.32 ms) followed by `/db/ready` 200. The failures were fast, because a refused TCP connection fails immediately rather than waiting out `connect_timeout=3`. The logs record the status code but **not the cause**: `app/ledger.py` catches `psycopg.Error`/`OSError` and re-raises `HTTPException(503, "database unavailable") from None` without logging. COBOL failures, by contrast, emit a `cobol_execution_failure` event with `error_type`. See Corrective actions.

> **Note:** the Gate 02 ALB checks `/ready` (COBOL), **not** `/db/ready`. During this outage, a Gate 02 task would have stayed ALB-healthy while every account and transfer request returned 503.

## Experiment 3 — Optional RDS reboot (sandbox only)

| Field | Value |
|---|---|
| Reboot requested? | **No.** Part D is optional, and the Gate 02 stack was deleted at 2026-12-06T22:06Z after Gate 02 (see `LAB03_GATE02_REPORT.md`). |
| Database identifier | n/a |
| RDS status transition / recovery time | n/a |
| Forced failover | Never applicable. The Gate 02 instance is Single-AZ, so a reboot would be a plain restart with downtime, not a failover. |
| Planned for later this week | Deferred, not abandoned. `infra/gate02.yaml` in this folder now pins `'16.16'` (the course's `'16.10'` is retired, as in Gate 02). `scripts/gate03_partd.sh` (written for this run) wraps the course scripts as `preflight` → `deploy` → `reboot` → `cleanup`. The `reboot` step polls the RDS status, `/health`, `/ready`, `/db/ready` and ALB healthy targets every 5 s into `evidence/partd-*/timeline.csv`, and checks that balances are unchanged afterwards. |

## Integrity evidence

`bash scripts/gate03_audit_local.sh` (read-only `scripts/gate03_audit.sql`), run after Experiment 1:

```text
 account_id | balance_cents
------------+---------------
       1001 |         99850
       1002 |         50150

 transfers = 23        entries = 46

 transfer_id | net_delta | entry_count
-------------+-----------+-------------
(0 rows)

 total_balance_cents | missing_ledger_transfers
---------------------+--------------------------
              150000 |                        0
```

| Field | Value |
|---|---|
| Sum of balances | **150000 cents** (unchanged from the seed) |
| Transfers | 23 = 1 (`verify.sh`) + 20 (concurrent) + 1 (idempotent) + 1 (rollback re-use) |
| Ledger entries per transfer | **2** (46 entries / 23 transfers) |
| Unbalanced-transfer query | **0 rows** |
| Missing-ledger query | **0** |

The 409 conflict, the insufficient-funds rejection and the 11 replays added no rows, which is why the count is 23 and not 36.

## Root cause and analysis

**What failed:** only the PostgreSQL container, stopped deliberately. Nothing in the application failed.

**What remained healthy:** the uvicorn process (`/health` 200) and the COBOL engine (`/ready` 200). Neither depends on the database. The API also degraded correctly: every DB-backed path returned a clean, fast 503 rather than hanging, crashing or returning stale data, and it recovered on its own because each request opens a fresh connection. No restart of the API was needed.

**Four separate signals:**

| Layer | Endpoint | Proves | During the outage |
|---|---|---|---|
| HTTP process liveness | `/health` | uvicorn is answering | 200 |
| COBOL readiness | `/ready` | the `finance` binary runs (`PING`) | 200 |
| Database readiness | `/db/ready` | a PostgreSQL connection and `SELECT` succeed | 503 |
| Transaction integrity | audit SQL | committed money is conserved and double-entry | 150000, 0 unbalanced |

The first three are point-in-time availability checks. The fourth is a correctness property of the data, and none of the three health endpoints can see it. A service can be "ready" on all three and still have a corrupted ledger, or be 503 on `/db/ready` with a perfectly intact one, as here.

**Why no committed transaction disappeared:**
1. **Atomic commits.** Each transfer runs in a single PostgreSQL transaction: the `transfers` insert, both balance updates and both `ledger_entries` rows. A transfer is either fully committed or fully absent. There is no half-posted state for an outage or a rejection to leave behind, which the rollback test showed by re-using the rejected UUID.
2. **Durability on commit.** PostgreSQL writes each commit to its write-ahead log (WAL) and flushes it to disk before acknowledging it. A `200 POSTED` therefore means the transfer is on disk. `docker compose stop` shut Postgres down cleanly, but even a crash would replay the WAL on the next start.
3. **State lives outside the containers.** The data directory is on the named volume `seir-m3-lab03_pgdata`, which `docker compose stop/start` keeps. The API holds no balances in memory. This is the same reason ECS task replacement did not lose data in Gate 02: the stateless task changes, but the RDS storage does not.
4. **Idempotency and locking under concurrency.** The `transfer_id` primary key with `ON CONFLICT DO NOTHING` let exactly one of 12 simultaneous duplicates post. Locking both account rows in ascending ID order with `SELECT … FOR NO KEY UPDATE` serialized 20 opposing transfers without lost updates or deadlocks. Gate 01 described this behaviour from the code; this gate demonstrated it.

## Corrective actions

1. **Readiness model:** keep the ALB health check on `/ready`. Moving it to `/db/ready` would make every task fail together during a database outage, and ECS would replace healthy tasks without fixing anything. Instead, make database health **observable and alarmed** separately:
   - log the swallowed exception class in `app/ledger.py`, for example a `db_unavailable` event with `error_type`, mirroring `cobol_execution_failure`, so a 503 can be attributed to refused connections, authentication, TLS or timeouts;
   - add a CloudWatch alarm on the rate of 503s from DB-backed routes, or a synthetic canary on `/db/ready`.
2. **Deployment hardening:** for anything beyond a disposable lab, run RDS **Multi-AZ** with `DeletionPolicy: Snapshot`, backup retention of at least 7 days and `DeletionProtection: true`. A reboot or AZ problem then becomes a roughly 1–2 minute failover instead of an outage of unpredictable length, and a stack deletion cannot silently destroy the ledger.

## Cleanup / retention decision

| Field | Value |
|---|---|
| Local Compose | `docker compose down -v` at 2026-12-06T23:40:50Z. Containers `api-1` and `db-1`, volume `seir-m3-lab03_pgdata` and network `seir-m3-lab03_backend` were removed; `docker volume ls` shows no `seir` volumes. The synthetic ledger was deliberately deleted because all evidence is recorded above, and Part D deploys its own fresh RDS ledger. `.env` kept locally (git-ignored). |
| AWS stack | Not deployed for Gate 03. The Gate 02 stack was cleaned up at 2026-12-06T22:06Z and the sweep was clean. |
