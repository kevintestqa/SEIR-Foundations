# Lab 03 Gate 01 Report — Persistent synthetic ledger (GnuCOBOL + FastAPI + PostgreSQL)

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-06 |
| Scope | Local only (Docker Compose). No AWS resources created. |
| Compose project | `seir-m3-lab03` (network `seir-m3-lab03_backend`, volume `seir-m3-lab03_pgdata`) |
| Sample transaction UUID (synthetic) | `3d17955e-3f83-4e37-9440-e8fb9927d843` ($25.00, 1001 → 1002) |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.2.1 on Apple Silicon (`arm64`) |
| System Python (`python3`) | 3.15.2 (Homebrew) |
| Python for unit tests | 3.12.15 in the virtual environment `~/.venvs/seir-lab02` (reused from Lab 02) |
| Docker / Compose | 29.9.3 / v5.7.1 |
| PostgreSQL | 16.16 (`postgres:16-bookworm`, `aarch64`) |
| API image | `seir-m3-lab03-api`, built natively for `arm64` (no `--platform` in `compose.yaml`) |

The system Python 3.15 cannot install the pinned `pydantic==2.12.5`, because `pydantic-core` has no 3.15 wheel. The unit tests therefore ran in the existing Python 3.12 venv, which matches the `python:3.12-slim-bookworm` base image. Result: **12 passed, 1 warning** (starlette `DeprecationWarning`).

## Acceptance checklist

| Item | Result | Evidence |
|---|---|---|
| `docker compose ps` shows healthy DB and running API | ✅ | `db … Up (healthy) 5432/tcp`; `api … Up 127.0.0.1:8080->8080/tcp` |
| Prior Lab 02 `/ready`, `/v1/interest` work through real COBOL | ✅ | `/ready` → `{"status":"ready"}`; `verify.sh` asserts interest `100.00` |
| Accounts 1001 and 1002 return synthetic balances | ✅ | `1000.00` / `500.00` |
| A $25 transfer changes balances exactly once | ✅ | `replayed:false` → 975.00 / 525.00 |
| Replaying a UUID does not change balances | ✅ | `replayed:true`, balances unchanged |
| Reusing a UUID with a changed payload returns 409 | ✅ | `409 {"detail":"idempotency key reused for different transfer"}` |
| Insufficient funds returns 409 with no partial posting | ✅ | `409 {"detail":"insufficient funds"}`; `transfers` count stayed at 2 |
| Each posted transfer has 2 ledger entries summing to 0 | ✅ | See ledger SQL below |
| API restart preserves balances | ✅ | 1001 = `973.75` after `docker compose restart api` |
| Database unavailable changes `/db/ready` to 503 | ✅ | See Step 8 table below |
| Volume deleted when the lab is complete | ✅ | `docker compose down -v` at 2026-12-06T21:46:47Z; see Cleanup |

## Transcript highlights

### First boot (schema initialisation)

```text
db-1  | /usr/local/bin/docker-entrypoint.sh: running /docker-entrypoint-initdb.d/001_schema.sql
db-1  | BEGIN
db-1  | CREATE TABLE
db-1  | CREATE TABLE
db-1  | CREATE TABLE
db-1  | INSERT 0 2
db-1  | COMMIT
db-1  | 2026-12-06 21:34:24.627 UTC [1] LOG:  database system is ready to accept connections
```

### Transfer and idempotent replay (Step 4)

```text
{"transfer_id":"3d17955e-3f83-4e37-9440-e8fb9927d843","status":"POSTED","replayed":false,"amount":"25.00"}
{"transfer_id":"3d17955e-3f83-4e37-9440-e8fb9927d843","status":"POSTED","replayed":true,"amount":"25.00"}
{"account_id":1001,"display_name":"Synthetic Checking","currency":"USD","balance":"975.00"}
{"account_id":1002,"display_name":"Synthetic Savings","currency":"USD","balance":"525.00"}
```

### Automated verification (Step 5)

```text
PASS: COBOL interest, Postgres readiness, persisted transfer, replay idempotency and balance conservation
Transfer ID: 21575db1-7261-4c08-9413-09b1626f029e Balances: 973.75 526.25
```

### Negative exercises (Step 8)

| Request | Expected | Actual |
|---|---|---|
| $5,000.00 from 1001 (balance $973.75) | 409 | `409 insufficient funds` |
| UUID `3d17955e…` reused with $99.00 | 409 | `409 idempotency key reused for different transfer` |
| amount `1.001` | 422 | `422 … exactly two digits` |
| amount `-5.00` | 422 | `422 … exactly two digits` |
| amount `1e3` | 422 | `422 … exactly two digits` |
| amount `0.00` | 422 | `422 amount must be positive` |
| `GET /v1/accounts/9999` | 404 | `404 account not found` |
| Balances after all of the above | unchanged | `973.75` / `526.25` |

Database stopped (`docker compose stop db`), then started again:

| Endpoint | DB stopped | DB restarted |
|---|---|---|
| `/health` | 200 | — |
| `/ready` (COBOL) | 200 | — |
| `/db/ready` | **503** | 200 |
| `/v1/accounts/1001` | **503** | 200, `973.75` |

## Ledger SQL output (Step 6 and final state)

```text
 account_id | balance_cents
------------+---------------
       1001 |         97375
       1002 |         52625

             transfer_id              | rows | net
--------------------------------------+------+-----
 21575db1-7261-4c08-9413-09b1626f029e |    2 |   0
 3d17955e-3f83-4e37-9440-e8fb9927d843 |    2 |   0

 entry_id |             transfer_id              | account_id | delta_cents
----------+--------------------------------------+------------+-------------
        1 | 3d17955e-3f83-4e37-9440-e8fb9927d843 |       1001 |       -2500
        2 | 3d17955e-3f83-4e37-9440-e8fb9927d843 |       1002 |        2500
        3 | 21575db1-7261-4c08-9413-09b1626f029e |       1001 |        -125
        4 | 21575db1-7261-4c08-9413-09b1626f029e |       1002 |         125

 transfers = 2, ledger_rows = 4, sum(balance_cents) = 150000 ($1,500.00, unchanged from seed)
```

## Discussion: atomicity, idempotency and locking

Each transfer runs inside a single PostgreSQL transaction. The `transfers` insert, the debit, the credit and both `ledger_entries` rows commit together or not at all. That is why every transfer shows exactly two ledger rows netting to zero, and why the total stayed at 150000 cents through every test. Atomicity was visible in the insufficient-funds test. The rejected $5,000 request had already inserted its `transfers` row before the balance check, yet `transfers` still held only two rows afterwards, because raising the 409 inside `db.transaction()` rolled the insert back. Idempotency comes from making the client-supplied `transfer_id` the primary key of `transfers`. A retry of the identical request hits `ON CONFLICT DO NOTHING` and returns `replayed:true` without moving money, while a reused key with a different amount is rejected with 409 rather than silently treated as the original. That protects against the common case of a client retrying after a network timeout, where it cannot know whether the first attempt succeeded. Locking addresses concurrent requests. The code locks both account rows in ascending ID order with `SELECT … FOR NO KEY UPDATE` before reading balances, so two transfers touching the same accounts queue instead of both spending the same funds. The consistent ordering prevents lock-order deadlocks. `NO KEY UPDATE` rather than `FOR UPDATE` avoids a deadlock with the foreign-key `KEY SHARE` locks the `transfers` insert already holds. Storing money as integer cents keeps the arithmetic exact, the same principle as COBOL's fixed-point `PIC 9(10)V99` in Lab 02. This gate did not exercise concurrency directly: all requests were sequential, so the locking behaviour is described from the code rather than demonstrated, and is the subject of Gate 03.

## Observations

- **Postgres is not reachable from the host.** `compose.yaml` publishes only the API (`127.0.0.1:8080`). The database listens on the private `backend` network, and the API reaches it by the service name `db`. All data access goes through the API's validated, parameterised code paths.
- **Two layers of rejection.** 422s are raised by Pydantic before any database connection is opened. 404s and 409s are raised inside the transaction and rolled back.
- **Health-check design for Gate 02.** With the database stopped, `/health` and `/ready` stayed 200 while `/db/ready` and account reads returned 503. An ALB health check should test what replacing the task can fix. Using `/db/ready` would make every task fail at once during a database outage, and ECS would cycle healthy app tasks without fixing anything. Database health belongs in alarms. The app degrades to clean 503s, as observed.
- **Persistence.** Balances survived both `docker compose restart api` and `docker compose stop/start db`, because state lives on the `pgdata` volume. The seed script runs only on first initialisation of an empty data directory.
- **Local `trust` authentication.** `initdb` enabled `trust` for local socket connections, which is why `docker compose exec db psql` needed no password. Network connections from the API still authenticate with the `.env` password. Gate 02 replaces this with RDS and Secrets Manager.

## Cleanup (Step 9)

| Field | Value |
|---|---|
| `docker compose down -v` run (UTC) | 2026-12-06T21:46:47Z |
| `seir-m3-lab03_pgdata` volume removed | yes. Containers `api-1` and `db-1`, volume `seir-m3-lab03_pgdata` and network `seir-m3-lab03_backend` were removed; `docker volume ls` shows no `seir-m3-lab03` volume. `.env` kept locally (git-ignored). |
