# Project 04 Gate A3 Report — Correlated audit telemetry and safe denials

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Local only. A3 gateway over stdio, A3 read adapter on `127.0.0.1:8765`, Lab 03 PostgreSQL in Docker Compose. No AWS resources created. |
| Repository baseline | `project04` branch at `52c2d5c` (upstream BalericaAI `main` at `9d8d49d`) |
| Builds on | Gate A2 environment: same venv, database, `seir_bank_reader` role, seed transfers and `.env` (see `project04_gate_a2/A2_REPORT.md`) |
| Data | Synthetic accounts 1001 / 1002 only |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`) |
| Python | 3.12.15, `~/.venvs/seir-p04` (`mcp` 2.4.0, `fastapi` 0.168.3, `pydantic` 2.14.4, `httpx` 0.29.0, `psycopg` 3.3.10, `uvicorn` 0.58.0) |
| PostgreSQL | 16.16, Compose project `seir-m3-lab03`, loopback override `127.0.0.1:55432` |
| Secrets | Reused from `project04_gate_a2/.env` (git-ignored, mode 600). Never printed. |

## What A3 adds over A2

| File | Change |
|---|---|
| `contracts/audit.py` | New strict `AuditEvent` (`extra="forbid"`): 10 fixed fields, enumerated `component`, `operation`, `outcome`, `reason_code`. No free-text, account, URL or payload fields. |
| `gateway/backend.py` | One UUID per tool call, sent as `X-Correlation-ID`; checks the adapter echoes the same ID; maps 403/404/422/5xx to reason codes; audit event on every allow/deny/error |
| `bank_read/app.py` | Middleware accepts a caller's correlation ID **only** with a valid service token and a canonical UUID; otherwise mints a new one. Returns it in `X-Correlation-ID` and audits every request. |
| `tests/test_a3_audit.py` | 7 new tests: schema, UUID validation, correlation, token leakage, sanitized denial, pre-HTTP input rejection |

## Local setup deviation: audit logging configuration

Started exactly as the README describes (`uvicorn bank_read.app:app ...`), the adapter emitted **0** audit events for two requests (one 200, one 403). Only uvicorn's access log appeared. `emit()` logs at INFO on the `seir.security.audit` logger, and nothing in the package configures that logger, so Python's default WARNING level drops every event. See finding A3-F1.

Workaround, outside the repo and with no course files changed:

| Component | Mechanism | Audit destination |
|---|---|---|
| Read adapter | `uvicorn --log-config` JSON: `seir.security.audit` at INFO to its own file; `uvicorn.access` to a separate file | `a3_bank_audit.log` |
| Gateway | Small runner that attaches a file handler to `seir.security.audit`, then runs `gateway.server` via `runpy`. Stdout stays reserved for MCP stdio. | `a3_gw_audit.log` |

## Definition of done

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Pydantic rejects unknown audit fields | ✅ | `test_audit_schema_forbids_secret_fields`; `python -m pytest -q`: **17 passed** (10 from A2 + 7 A3) |
| 2 | Gateway sends the same UUID the adapter returns | ✅ | Every gateway event that reached the adapter has a bank event with the identical `correlation_id` (join table below) |
| 3 | Only an authenticated service header can supply a trusted correlation ID | ✅ | Header trust tests below |
| 4 | Backend 403/404/5xx returned as safe errors without internal payloads | ✅ | Client receives only `Error executing tool <name>` for all 8 failures. See A3-F2. |
| 5 | Invalid tool inputs fail before HTTP calls | ✅ | `account_id=-5` and `limit=51` produced gateway `INVALID_INPUT` events and **no** bank event |
| 6 | Audit logs contain no tokens, raw account data, SQL or URL query strings | ✅ | Privacy scan below. The uvicorn access log is a separate channel. See A3-F5. |
| 7 | SELECT-only bank role and no financial write MCP tool | ✅ | Role unchanged from A2 (proven SELECT-only there); no write tools; ledger identical before and after all calls, including a DB restart |
| 8 | Results and deviations recorded | ✅ | This report |

## Correlation header trust (DoD 3)

Direct requests to `GET /internal/v1/accounts/1001`, comparing the `X-Correlation-ID` sent with the one returned.

| Request | Sent | Returned | Result |
|---|---|---|---|
| No token + forged ID | `11111111-2222-4333-8444-555555555555` | `2a64c4c0-…` (new) | Ignored ✅ |
| Valid token + canonical ID | `11111111-2222-4333-8444-555555555555` | same | Propagated ✅ |
| Valid token + uppercase ID | `ABCDEF12-3456-4789-ABCD-EF1234567890` | `abcdef12-3456-4789-abcd-ef1234567890` | Normalized ✅ |
| Valid token + braced ID | `{abcdef12-…-ef1234567890}` | `cfc0b79b-…` (new) | Rejected ✅ |
| Valid token + dashless hex | `abcdef1234564789abcdef1234567890` | `8a8afd7f-…` (new) | Rejected ✅ |
| Valid token + injection string | `evil" injected` | `5df5b8b6-…` (new) | Rejected ✅ |

## End-to-end MCP run and audit correlation

MCP client → stdio → gateway runner → A3 adapter → PostgreSQL. Eleven tool calls across five gateway sessions. The DB scenario stopped and restarted the `seir-m3-lab03-db-1` container.

| Scenario | Gateway event (outcome / reason / status) | Bank event with the same `correlation_id` |
|---|---|---|
| summary 1001 | allow / OK / 200 | allow / OK / 200 |
| summary 9999 | deny / NOT_FOUND / 404 | deny / NOT_FOUND / 404 |
| summary −5 | deny / INVALID_INPUT / 422 | — (no bank call) |
| history `limit=51` | deny / INVALID_INPUT / 422 | — (no bank call) |
| history 1001 page 1 | allow / OK / 200 | allow / OK / 200 |
| 1001 cursor reused on 1002 | deny / INVALID_INPUT / 422 | deny / INVALID_INPUT / 422 |
| wrong service token | deny / UNAUTHORIZED / 403 | — (bank logged 403 under a **new** ID; see A3-F4) |
| adapter unreachable (`:8799`) | error / DEPENDENCY_UNAVAILABLE / 503 | — (nothing listening) |
| non-TLS remote endpoint | error / INVALID_CONFIGURATION / 503 | — (refused before connecting) |
| database stopped | error / DEPENDENCY_UNAVAILABLE / 503 | error / DEPENDENCY_UNAVAILABLE / 503 |
| database restarted | allow / OK / 200 | allow / OK / 200 |

Totals: 11 gateway events, 7 bank events, 1 bank event without a gateway match (the wrong-token 403).

Sample gateway event:

```json
{"schema_version": "1.0", "event_id": "38a9a69c-c3bd-4c91-af42-c2bdf8f12c9b", "timestamp": "2026-12-20T20:01:48.093393Z", "correlation_id": "be492a82-6b38-4839-aa7b-d5ada76fa930", "component": "mcp_gateway", "operation": "get_account_summary", "outcome": "allow", "reason_code": "OK", "status_code": 200, "duration_ms": 0}
```

Ledger:

```text
before: {1001: 89000, 1002: 61000} cents, transfers = 5
after:  {1001: 89000, 1002: 61000} cents, transfers = 5
unchanged: True
```

## Privacy scan (DoD 6)

Occurrence counts per log file.

| Pattern | Gateway audit | Bank audit | uvicorn access log |
|---|---|---|---|
| Service token | 0 | 0 | 0 |
| Cursor signing key | 0 | 0 | 0 |
| Reader DB password | 0 | 0 | 0 |
| Account number `1001` | 0 | 0 | 12 |
| Account number `9999` | 0 | 0 | 1 |
| Query string `cursor=` | 0 | 0 | 1 |
| Query string `limit=` | 0 | 0 | 2 |
| SQL `SELECT` | 0 | 0 | 0 |
| Balance `890.00` / name `Synthetic` | 0 | 0 | 0 |
| `http` | 0 | 7 | 0 |

The 7 `http` hits in the bank audit log are the `operation` value `http_read`, not URLs.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| A3-F1 | Medium | Run as documented, **no audit events are emitted**. `emit()` logs at INFO and the package configures no handler or level for `seir.security.audit`. The tests pass because pytest's `caplog` captures all levels. | Worked around locally (logging config + runner). Upstream should ship a logging config, or `emit()` should not depend on the root logger level. Must be resolved before A4, or CloudWatch receives no audit trail. |
| A3-F2 | Low | The client never receives the correlation ID on failure. `BackendError` builds a safe message containing it, but MCP SDK v2 replaces non-`ToolError` exceptions with `Error executing tool <name>`. | Raise `mcp.server.mcpserver.exceptions.ToolError(str(exc))` from the tools so the safe message (reason + ID) reaches the client |
| A3-F3 | Low | Successful gateway events hard-code `duration_ms=0`; only the error path measures time | Latency metrics from gateway allow events are meaningless until fixed |
| A3-F4 | Trade-off | When the service token is wrong, the adapter correctly refuses the caller's ID and mints a new one, so that 403 cannot be joined to the gateway event | Accepted: spoof resistance over correlation for unauthenticated traffic. Time-window correlation is the fallback. |
| A3-F5 | Low | Audit logs are clean, but uvicorn's access log still records account numbers and cursors in request paths (A2-F2 unchanged) | Disable or filter access logs before forwarding to CloudWatch in A4 |
| A3-F6 | Info | Gateway stderr still carries full tracebacks (337 lines for 8 failures) | Separate from the audit channel; keep out of CloudWatch audit streams |

## Cleanup

Left running for the next gate:

- Compose project `seir-m3-lab03` (`db`, `api`) with the loopback Postgres override
- A3 `bank_read` adapter on `127.0.0.1:8765` with the audit logging config

When finished: stop the adapter, then `docker compose down -v` in `seir_module3_lab03_gate04` (deletes the synthetic volume and the `seir_bank_reader` role).

## Declarations

- [x] Synthetic data only; no real account data, PII or production systems.
- [x] No secrets, tokens or passwords in this report or in Git.
- [x] Local results only; no claim of AWS deployment.
- [x] No course files modified; logging configuration applied from outside the repo.
- [x] No ledger writes through MCP.
