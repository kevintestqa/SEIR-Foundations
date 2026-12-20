# Project 04 Gate A2 Report — Two read-only MCP tools and a private banking read adapter

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Local only. MCP gateway over stdio, read adapter on `127.0.0.1:8765`, Lab 03 PostgreSQL in Docker Compose. No AWS resources created. |
| Repository baseline | `project04` branch at `6ae642b` (upstream BalericaAI `main` at `9d8d49d`) |
| Data | Synthetic accounts 1001 / 1002 only |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`) |
| Python | 3.12.15 in a new virtual environment `~/.venvs/seir-p04`. The system Python 3.15 has no `pydantic-core` wheel, as in Lab 03. |
| Key packages | `mcp` 2.4.0, `fastapi` 0.168.3, `pydantic` 2.14.4, `httpx` 0.29.0, `psycopg` 3.3.10, `uvicorn` 0.58.0, `pytest` 9.2.0 |
| Docker / Compose | 29.9.3 / 5.7.1 |
| PostgreSQL | 16.16 (`postgres:16-bookworm`), Lab 03 Gate 04 Compose project `seir-m3-lab03`, fresh volume |
| `.env` | Generated with `openssl rand -hex`: `BANK_READ_TOKEN` (64 hex), `CURSOR_SIGNING_KEY` (64 hex), reader password (48 hex) in `BANK_READ_DSN`. Mode 600, git-ignored by `module3/project04/.gitignore`. Never printed. |

## Local setup deviations

| Item | Change | Reason |
|---|---|---|
| Postgres port | Compose override file (outside the repo) publishing `127.0.0.1:55432 -> 5432` | Lab 03 does not publish the DB port, and the A2 adapter runs on the host. Loopback only. |
| `.env.example` | Not present in the package; `.env` written directly | README references a file that the upstream cleanup does not ship |
| Seed transfers | 5 transfers posted through the Lab 03 API (`POST /v1/transfers`) | The seed has accounts but no transfers, so history would be empty. Writes went through the bank's own API, never through MCP. |

No course files were modified.

## Provisioning

1. `bank_read/sql/grant_readonly.sql` applied unchanged as `seir_app` via `docker exec -i ... psql < file`.
2. Reader password set with `ALTER ROLE seir_bank_reader PASSWORD ...` piped over stdin, so it never appeared on a command line or in output.

Seed transfers (synthetic):

| # | From → To | Amount |
|---|---|---|
| 1 | 1001 → 1002 | 25.00 |
| 2 | 1002 → 1001 | 10.50 |
| 3 | 1001 → 1002 | 3.25 |
| 4 | 1001 → 1002 | 100.00 |
| 5 | 1002 → 1001 | 7.75 |

Resulting balances: 1001 = 890.00, 1002 = 610.00, total 1500.00 (conserved).

## Definition of done

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Test suite passes | ✅ | `python -m pytest -v`: **10 passed** (3 backend, 4 contract, 3 gateway) |
| 2 | Tool list contains only two permitted reads | ✅ | Real MCP stdio client `list_tools()`: `get_account_summary(account_id)`, `get_transaction_history(account_id, limit, cursor)` |
| 3 | Invalid identifiers, limits, extra fields, malformed cursors fail | ✅ | See negative tests below |
| 4 | Missing/invalid service token → 403; missing config fails closed | ✅ | No token 403, wrong token 403; gateway with no env returns a tool error |
| 5 | MCP cannot mutate RDS or invoke transfers | ✅ | No write tools; `POST` to adapter → 405; gateway process receives no DSN |
| 6 | DB role SELECT-only, proven on a real database | ✅ | See privilege proof below |
| 7 | Account and history reads against seeded records, ledger unchanged | ✅ | See end-to-end run below |

## DB privilege proof (DoD 6)

Connected from the host **as** `seir_bank_reader`: `rolsuper=false`, `rolcreaterole=false`, `rolcreatedb=false`.

```json
[{"table": "accounts",       "select": true,  "insert": false, "update": false, "delete": false},
 {"table": "transfers",      "select": true,  "insert": false, "update": false, "delete": false},
 {"table": "ledger_entries", "select": false, "insert": false, "update": false, "delete": false}]
```

| Attempt as reader | Result |
|---|---|
| `UPDATE accounts SET balance_cents = balance_cents + 100 ...` | denied `42501 InsufficientPrivilege` |
| `INSERT INTO transfers ...` | denied `42501` |
| `DELETE FROM transfers` | denied `42501` |
| `SELECT count(*) FROM ledger_entries` | denied `42501` |
| `CREATE TABLE pwn (x int)` | denied `42501` |

## Read adapter checks (curl)

| Request | Status | Body |
|---|---|---|
| `GET /internal/health` | 200 | `{"status":"alive"}` |
| account 1001, no token | 403 | `forbidden` |
| account 1001, wrong token | 403 | `forbidden` |
| account 1001, valid token | 200 | `balance "890.00"` |
| account 9999 | 404 | `account not found` |
| history `limit=999` | 422 | `less than or equal to 50` |
| history `cursor=AAAA` | 422 | `invalid cursor` |
| `POST` account route | 405 | `Method Not Allowed` |
| `GET /docs` | 404 | (OpenAPI disabled) |

## End-to-end MCP run (DoD 7)

MCP client → stdio → `gateway.server` (env: `BANK_READ_BASE_URL`, `BANK_READ_TOKEN` only) → adapter → PostgreSQL as `seir_bank_reader`.

| Step | Result |
|---|---|
| `get_account_summary(1001)` | `Synthetic Checking`, USD, `890.00`, envelope with correlation ID |
| `get_account_summary(1002)` | `Synthetic Savings`, USD, `610.00` |
| `get_transaction_history(1001, limit=2)` paged to the end | 5 items over 3 pages (2/2/1), newest first, all unique, directions and counterparties correct |

Negative MCP calls, with where each was stopped:

| Call | Client sees | Stopped at | Evidence |
|---|---|---|---|
| `get_account_summary(-5)` | generic tool error | Gateway Pydantic (`AccountInput`, `greater_than`) | No request in adapter access log |
| `get_transaction_history(1001, limit=51)` | generic tool error | Gateway Pydantic (`HistoryInput`, `less_than_equal`) | No request in adapter access log |
| 1001's cursor reused on 1002 | generic tool error | Adapter cursor check | Adapter log: `GET /internal/v1/accounts/1002/transactions?...` → 422 |

Ledger before and after the run:

```text
before: {1001: 89000, 1002: 61000} cents, transfers = 5
after:  {1001: 89000, 1002: 61000} cents, transfers = 5
ledger unchanged: True
```

Secret leakage check: `BANK_READ_TOKEN`, `CURSOR_SIGNING_KEY` and the reader password appear **0** times in the gateway stderr and adapter logs.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| A2-F1 | Medium | Account existence is observable (200 vs 404), and the shared service token can read any account | Known Gate A gap (A1-F3). Per-account authorization arrives in B2 (OPA account grants). |
| A2-F2 | Low | The pagination cursor is HMAC-signed but not encrypted. Base64 decoding reveals `{"a":1001,"t":"<timestamp>","id":"<transfer uuid>"}`, and uvicorn's access log records the full cursor in the query string. | Tamper-proof, not confidential. Consider disabling access logs or encrypting the cursor before handling real data. |
| A2-F3 | Low | Client errors are generic (good), but the gateway writes full tracebacks to stderr (140 lines for three failures) | A3 replaces this with structured allow/deny/error audit events |
| A2-F4 | Info | README references `.env.example`, which the package does not include | `.env` generated locally |

## Cleanup

Left running at report time for Gate A3, which extends the same code:

- Compose project `seir-m3-lab03` (`db`, `api`) with the loopback Postgres override
- `bank_read` adapter on `127.0.0.1:8765` (background `uvicorn`)

When finished: stop the adapter, then `docker compose down -v` in `seir_module3_lab03_gate04` (deletes the synthetic volume, including the `seir_bank_reader` role).

## Declarations

- [x] Synthetic data only; no real account data, PII or production systems.
- [x] No secrets, tokens or passwords in this report or in Git.
- [x] Local results only; no claim of AWS deployment.
- [x] No ledger writes through MCP; seed transfers made through the Lab 03 API.
