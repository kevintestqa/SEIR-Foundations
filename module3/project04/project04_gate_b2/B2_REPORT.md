# Project 04 Gate B2 Report — OAuth JWT validation and OPA authorization

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Local B2 stack (OPA, A4 MCP server, B2 proxy) on loopback, with **real Cognito tokens**. One AWS resource: the Cognito identity stack. No ECS. |
| Repository baseline | `project04` branch after `28cd8d0` (B1 review) |
| Identity provider | Amazon Cognito, stack `seir-m3-project04-identity` (student addition, `module3/project04/identity/`) |
| Data | Synthetic accounts 1001 / 1002 only |
| Result | 8/8 acceptance criteria met; one course-code change required (B2-F1) |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`) |
| Python | 3.12.15, `~/.venvs/seir-p04`; `PyJWT` 2.15.1, `mcp` 2.4.0, `pytest-bdd` 9.0.1 |
| OPA | `openpolicyagent/opa:1.10.1` (the version pinned in B3's `Dockerfile.opa`), Docker, published to `127.0.0.1:8181` |
| Backend | A3 bank read adapter on `127.0.0.1:8765` → Lab 03 Postgres (Docker), `seir_bank_reader` from Gate A2 |

## Course-code change (student)

| File | Change | Reason |
|---|---|---|
| `b2/identity.py` (B2, B3 and B4 copies) | Removed `'nbf'` from the PyJWT `require` list; comment added | Cognito M2M access tokens carry no `nbf` claim, so every real token was rejected 401. PyJWT still enforces `nbf` when present. See B2-F1. |
| `tests/test_b2.py` (B2, B3 and B4 copies) | Token helper drops claims passed as `None`; new `test_missing_nbf_accepted` | Regression test for the change; `test_future_nbf` still passes |

## Identity stack

`identity/cognito.yaml` (deployed with `aws cloudformation deploy`): Essentials user pool, domain,
resource server `seir-mcp` with scope `banking:read`, clients `seir-b-observer` and `seir-b-other`, and a
V3 pre token generation Lambda.

Decoded claims of a real observer token (identifiers truncated, token never printed):

```json
{"sub": "…621u5luhc0hf8o8mol99", "account_ids": [1001], "roles": ["ledger_observer"],
 "iss": "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_TSA7oRJGU", "version": 2,
 "client_id": "…621u5luhc0hf8o8mol99", "aud": "…621u5luhc0hf8o8mol99", "token_use": "access",
 "scope": "seir-mcp/banking:read banking:read", "auth_time": 1797801183, "exp": 1797802082, "iat": 1797801183}
```

Header: `alg: RS256`. The `other` client's token has `roles: []`, `account_ids: []` and its own `aud`.
**No `nbf` claim**, although the AWS pre token generation claims table lists `nbf` as a default access-token claim.

Reproducing the verifier's `jwt.decode` call on that token:

```text
require=[iss, sub, aud, exp, iat, nbf]: REJECTED -> MissingRequiredClaimError: Token is missing the "nbf" claim
require=[iss, sub, aud, exp, iat]:      VALID (signature, iss, aud, exp all verified)
```

## Local stack

| Component | Binding | Command |
|---|---|---|
| OPA 1.10.1 | `127.0.0.1:8181` (Docker port publish) | `opa run --server --addr=0.0.0.0:8181 --log-level=error /policies/banking.rego` |
| A4 MCP server | `127.0.0.1:8001` | `PYTHONPATH=<gate_a4> B2_LOOPBACK_ONLY=yes python scripts/start_private_mcp.py` with A2 `.env` |
| B2 proxy | `127.0.0.1:8000` | `python -m b2.serve` with `MCP_ISSUER`, `MCP_JWKS_URL`, `MCP_AUDIENCE` from the identity stack, plus a runner that configures logging (B2-F3) |

Startup deviations: `--log-level=warn` (copied from B3) is rejected by OPA 1.10.1 (B2-F2); the A4 MCP
server needs A4 on `PYTHONPATH`, as the README notes.

## Test results

| Suite | Result |
|---|---|
| `python -m pytest -q` (B2, mocked IdP and OPA) | **23 passed** (22 original + `test_missing_nbf_accepted`); identical in B3 and B4 copies |
| `opa test /policies -v` (OPA 1.10.1) | **4/4 PASS**; coverage **94.3%**, line 24 (`fraud_investigator` role) never exercised |
| Live, real Cognito tokens (`qa/features/b2_live_identity.feature`, `pytest -m local`) | **14/14 passed** |

Live scenarios:

| Token | Request | Expected | Got |
|---|---|---|---|
| observer | MCP SDK client: initialize, `tools/list`, summary 1001, history 1001 | two read tools, no errors | ✅ tools = `get_account_summary, get_transaction_history`; balance `890.00`; 2 history items |
| observer | `get_account_summary(1001)` | 200 | 200 ✅ |
| observer | `get_transaction_history(1001, limit=2)` | 200 | 200 ✅ |
| observer | `get_account_summary(9999)` | 403 | 403 ✅ (`POLICY_DENY`) |
| observer | `get_account_summary(1002)` | 403 | 403 ✅ (`POLICY_DENY`) |
| observer | `transfer_funds(...)` | 400 | 400 ✅ (`INVALID_INPUT`) |
| observer | extra argument `sql=select` | 400 | 400 ✅ |
| observer | `account_id=9999 role=fraud_investigator` in arguments | 400 | 400 ✅ (role spoof rejected) |
| observer | `resources/list` | 403 | 403 ✅ (`UNSUPPORTED_TOOL`) |
| other (real token, wrong audience) | summary 1001 | 401 | 401 ✅ |
| tampered observer (`account_ids` += 9999) | summary 9999 | 401 | 401 ✅ (signature check) |
| alg=none | summary 1001 | 401 | 401 ✅ |
| none | summary 1001 | 401 | 401 ✅ |
| observer, OPA container stopped | summary 1001 | 503 | 503 ✅ (`POLICY_UNAVAILABLE`), then 200 after restart |

## Acceptance criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Authorized principal reads entitled accounts; cannot read another account | ✅ | Live: 1001 → 200; 9999 and 1002 → 403 with the same valid token |
| 2 | Forged, expired, wrong-issuer, wrong-audience, unsupported-algorithm tokens → 401 | ✅ | Live: tampered, wrong audience, alg=none, missing token → 401. Mocked: `test_expired`, `test_wrong_issuer`, `test_wrong_alg`, `test_future_nbf` |
| 3 | Missing/unsupported tool, extra arguments and JSON batches rejected | ✅ | Live: `transfer_funds`, `sql=`, `role=` → 400; `resources/list` → 403. Mocked: `test_unknown_tool`, `test_batch_disallowed`, `test_pydantic_extra` |
| 4 | OPA undefined, down or malformed fails closed | ✅ | Live: OPA stopped → 503, no allow. Mocked: outage, undefined and list-response tests |
| 5 | No client JWT forwarded upstream; `BANK_READ_TOKEN` independent | ✅ | `b2/proxy.py:120-123`: upstream headers are a fixed set (`content-type`, `accept`, `mcp-protocol-version`, `x-correlation-id`); no `Authorization`. Gateway → bank uses A4's separate service token. |
| 6 | Audit log has correlation ID, method, outcome, duration; never token or balance | ✅ | 22 audit lines for the run; each has `correlation_id`, `method`, `outcome`, `reason_code`, `duration_ms`. Scan: JWT fragments 0, balance `890.00` 0, account `9999` 0, client ID 0. See B2-F3. |
| 7 | `opa test` passes; MCP SDK client invokes approved tool through the proxy | ✅ | OPA 4/4; SDK flow passed with a real token |
| 8 | Network controls prevent bypassing the proxy | ✅ (local) | MCP server bound to `127.0.0.1:8001`, OPA published only to `127.0.0.1:8181`. In ECS, B3's security groups own this. |

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| B2-F1 | High (pre-fix) | The verifier required `nbf`, which Cognito M2M access tokens never include (and the pre token Lambda cannot add), so every legitimate Cognito token returned 401. Neither the mocked tests nor the AWS docs table revealed it; only a real token did. | Student change in B2, B3 and B4: `nbf` validated when present, not required; regression test added |
| B2-F2 | High (for B3) | B3's `Dockerfile.opa` runs OPA 1.10.1 with `--log-level=warn`, which that version rejects (`must be one of {debug,info,error}`). The sidecar would exit at startup and every tool call would fail closed with 503. | Fix before B3: `--log-level=error` |
| B2-F3 | Medium | Neither `b2/serve.py` nor B3's `b3/serve_proxy.py` configures logging, so the proxy's `LOG.info` audit events are dropped at Python's default WARNING level (the A3-F1 defect again). They appeared here only because the local runner configured logging. | Fix before B3, or B3 will have no proxy audit trail in CloudWatch |
| B2-F4 | Low | Denied responses carry no `X-Correlation-ID` header; only allowed responses do. The audit log has the ID for every request, but a client cannot quote it for a denial. | Return the header on all responses |
| B2-F5 | Low | The audit event records `subject_present` but not which client or account, so "who tried account 9999" cannot be answered from logs alone | Privacy trade-off; consider a hashed subject (B1 §4 `subject_hash`) for Gate D investigations |
| B2-F6 | Low | Rego tests cover 94.3%: no test for the `fraud_investigator` role, for a principal with no valid role, or for an invalid `purpose` | Add three Rego tests |
| B2-F7 | Info | Policy outages are logged with `outcome: deny` and `reason_code: POLICY_UNAVAILABLE`, not `outcome: error` | Acceptable; reason code distinguishes it |
| B2-F8 | Info | Live confirmation of B1-F1: `/.well-known/oauth-protected-resource` advertises `"resource": "<client id>"` instead of a URL | As recorded in B1 |

Resolved from B1: **B1-F6** (the Lambda's `scopesToAdd` produces the bare `banking:read`, no policy change needed) and the **forged-signature** gap from B1-F4 (covered live by the tampered-token scenario).

## Still running

| Item | State |
|---|---|
| Cognito stack `seir-m3-project04-identity` | Left deployed for B3 (no MAU or per-client charge) |
| Local: OPA container `seir-b2-opa`, A4 MCP (8001), B2 proxy (8000), A3 adapter (8765), Lab 03 Compose | Running; stop when finished |

## Declarations

- [x] Synthetic data only; no real account data, PII or production systems.
- [x] No secrets, tokens or passwords in this report or in Git; token claims shown with identifiers truncated.
- [x] Course code changed only where documented above (B2-F1).
- [x] No ledger writes through MCP.
