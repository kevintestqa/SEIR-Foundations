# Gate B4 — Security Validation Report

Follows the structure of the course template `INCIDENT_REPORT_B4.md`.

- Student: Kevin Willocks
- Date (UTC): 2026-12-20
- Git commit / policy revision: `project04` branch at `cae0b87` plus the B4 source sync below; `policies/banking.rego` SHA-256 `cbc3edeb52d5b503…`
- AWS account alias and Region (no secrets): `4615…7802` (redacted), us-east-1
- B3 ECS cluster and service identifiers: cluster `seir-m3-lab03-gate02-Cluster-*` (Lab 03 cluster); services `seir-m3-project04-b3-GatewayService-jukKQvg515ud`, `seir-m3-project04-b3-BankService-KH0vA6g3BaHn` (deployed 2026-12-20 21:38–21:56Z, since torn down)
- Synthetic scope / test authorization: synthetic accounts 1001 and 1002 in the student's own sandbox account; instructor-sanctioned lab; no external targets, no ledger writes through MCP

## Evidence sources

| Source | What it proves | Where |
|---|---|---|
| B4 local suite | 83 tests (mocked IdP, OPA and upstream), including 12 adversarial tests | `scripts/b4_validate_local.sh`; JUnit SHA-256 `1d0d0caa28f41a60…` |
| Rego in the pinned image | Policy engine, not a mock | `docker run seir-b4-opa test /policies -v` |
| B2 live run (real Cognito tokens, local proxy) | Allow/deny/fail-closed with correlation IDs | `project04_gate_b2/B2_REPORT.md`; proxy log SHA-256 `979dc4bb92d72830…` |
| B3 live run (ECS, in-VPC probes) | Positive and negative identity, TLS, network isolation, A4 retirement, audit | `project04_gate_b3/B3_REPORT.md`; probe log SHA-256 `e267e2185e222d1c…` |
| B4 read-only AWS inspection (run against live B3) | Services running, A4 bypass at zero, SG listing | `scripts/b4_verify_aws_readonly.sh`; output SHA-256 `6bedf09dd0e5e823…` |

Evidence logs were scanned before hashing: 0 occurrences of `eyJ` (JWT), `PRIVATE KEY` or client secrets.

## Local validation

| Check | Result |
|---|---|
| `bash scripts/b4_validate_local.sh` | **PASS, 83 tests, 0 failures, 0 skipped** (`evidence/b4-local-evidence.json`, git-ignored) |
| `opa test /policies -v` in the B4 OPA image (OPA 1.10.1) | **PASS 4/4** |
| B4 source sync | B4 ships a copy of the B3 source. It lacked the five B3 fixes (`infra/b3.yaml` ServiceRegistries, `Dockerfile.opa` log level, audit logging for three entrypoints). Synced from B3 so that B4's own `deploy.sh` would not hit the same failures (B4-F4). |

## Evidence summary

| Test ID | Input category (no token/data) | Expected | Observed | Correlation ID | Pass/Fail |
|---|---|---|---|---|---|
| JWT-01 | wrong audience (genuinely signed Cognito token for a second client) | 401 | 401 (B2 local and B3 in-VPC) | B2: `bd9e75a1-…` (`UNAUTHORIZED`) | Pass |
| OPA-01 | out-of-scope account (observer token, account 9999) | 403 | 403 (B2 local and B3 in-VPC) | B2: `5d48427f-…` (`POLICY_DENY`) | Pass |
| OPA-02 | policy unavailable (OPA container stopped) | 503 | 503, then 200 after restart (B2 local) | B2: `9d7f03b5-…` (`POLICY_UNAVAILABLE`) | Pass |
| NET-01 | legacy A4 bypass | runningCount=0 | desired 0 / running 0 (`retire_legacy_a4.sh`, B3 `verify.sh`, B4 read-only script, QA scenario) | n/a (ECS describe-services) | Pass |
| TLS-01 | invalid hostname or CA | rejected | public-CA trust store → rejected; lab CA + `wrong.seir-b3.internal` → rejected; lab CA + correct name → ok (B3 in-VPC) | n/a (handshake) | Pass |
| AUD-01 | correlated event | matched IDs | gateway → bank IDs matched 3/3; **proxy → gateway/bank matched 0/3** (B3) | proxy `60f8b439-…`, bank `b3bb25f1-…` | **Partial** (B3-F5) |

## Extended security matrix (README)

| Test | Expected | Observed | Evidence |
|---|---|---|---|
| Valid issuer/audience/scope/role/account | Permitted read | 200; MCP SDK flow ok; balance `890.00` (B2), account read in B3 | B2 `fb4984c0-…` (`allow/OK`); B3 probe |
| Valid identity, unlisted account | 403 | 403 for 9999 and 1002 | OPA-01 |
| Expired / wrong issuer / wrong audience / ID token | 401 | Wrong audience, tampered, `alg=none`, no token: 401 live. Expired, wrong issuer, ID token: 401 in mocked tests (`test_expired`, `test_wrong_issuer`, `test_id_token_explicitly_rejected`; B4 parametrized `test_wrong_claim_never_reaches_mcp`) | B2/B3 reports; B4 suite |
| Unknown write tool / extra arguments | 400 | `transfer_funds`, `sql=`, `role=` → 400 live; no upstream call (mocked count) | B2 `a05abd6c-…` (`INVALID_INPUT`); `test_write_capability_not_available` |
| Unavailable / undefined OPA decision | 503 | 503 live; undefined/malformed → fail closed (mocked) | OPA-02; `test_invalid_opa_reply_fails_closed` |
| MCP listener bypass | Network unreachable | ClientSG → `mcp-auth:8001` and `:8181` blocked (B3 in-VPC) | B3 probe |
| Legacy A4 MCP endpoint | 0 running tasks | 0 | NET-01 |
| TLS untrusted / incorrect hostname | Handshake refused | Refused | TLS-01 |
| RDS use by MCP gateway | Prohibited | GatewaySG → RDS 5432 blocked; gateway task has no DB secret | B3 probe and task definition |
| Token pass-through to bank | Absent | Proxy forwards a fixed header set without `Authorization` (`b2/proxy.py:120-123`); mocked upstream asserts no `authorization` header (`test_no_bearer_token_is_forwarded`) | Code review + B4 suite |
| Upstream redirect | Not followed | 502 on upstream 302 | `test_upstream_redirect_is_not_followed` |
| Prompt-borne role assertion | Ignored | `role=fraud_investigator` in arguments → 400 live; `test_prompt_role_spoofing_is_not_identity` | B2 report; B4 suite |

## Stop conditions

| Condition | Status |
|---|---|
| Any bypass / direct MCP access | None: A4 MCP at zero; 8001 and 8181 unreachable from ClientSG |
| Unexpected authorization | None observed across B2 and B3 runs |
| Unbalanced ledger | None: 1001 + 1002 = 1500.00 before and after all runs |
| Exposed token | None in any log (B2 proxy log, B3 CloudWatch, probe logs) |
| Weak or expired certificate | 7-day lab CA, valid during testing, deleted at teardown |
| Note | Before the B3-F4 fix, internal request URLs with account numbers reached CloudWatch (no tokens or secrets). Fixed, redeployed and retested on fresh traffic. |

## Findings and remediation

| Finding ID | Severity | Source | Affected control | Sanitized evidence | Proposed remediation | Owner | Retest result |
|---|---|---|---|---|---|---|---|
| B4-F1 | Medium | B4 suite review | Audit evidence | `test_audit_logging_does_not_contain_token` uses `caplog.at_level(INFO)`, which captures records even when production configures no handler; this is why missing logging (A3-F1, B3-F3) passed every test | Add a test that starts each entrypoint (or calls its setup) and asserts the audit loggers are enabled at INFO and `httpx` is not | Student / course | Open |
| B4-F2 | Low | B4 suite review | Token passthrough | `test_no_bearer_token_is_forwarded` checks only the `authorization` header name | Assert the token string is absent from all forwarded headers and the body | Course | Open |
| B4-F3 | Low | B4 read-only script output | Network review | `b4_verify_aws_readonly.sh:27` queries `Egress: IpPermissions`; output showed ingress twice in all three SGs | Use `IpPermissionsEgress` | Course | Open (evidence: output hash `6bedf09d…`) |
| B4-F4 | High (pre-fix) | Source comparison | Deployability | B4's copy of the B3 source carried the three deploy-breaking B3 defects | Synced from fixed B3 | Student | Fixed; 83/83 tests and OPA 4/4 after sync |
| B3-F5 | Medium | B3 CloudWatch | Correlation (AUD-01) | Proxy IDs found in 0/3 gateway and bank events; gateway → bank 3/3 | Pass the proxy correlation ID through MCP request metadata into the gateway backend | Course | Open |
| B1-F2 | Medium | B3 template | Service identity | Gateway → bank uses A4's static shared token over pinned-CA TLS; no workload identity or mTLS | Workload identity / mTLS (beyond lab scope) | Course | Accepted for lab |
| B2-F4 | Low | B2 live run | Investigability | Denied responses carry no `X-Correlation-ID` header | Return the header on every response | Course | Open |
| B1-F4 | Medium | B1 review | Abuse resistance | No rate limiting or replay control anywhere in Gates A–B | Add per-client rate limits at the proxy | Course | Open |
| Legacy | Info | README operational note | Scope | Lab 03 public HTTP ALB and the A4 read adapter remain separate legacy surfaces | Out of B4 scope; no end-to-end Zero Trust claim is made | — | — |

Resolved and retested during Gate B: B2-F1 (`nbf`), B2-F2/B3-F2 (OPA log level), B2-F3/B3-F3 (audit logging), B3-F1 (ServiceRegistries), B3-F4 (httpx URL leak), B1-F6 (scope), forged-signature coverage (tampered token, live).

## Definition of done (README)

| Item | Result |
|---|---|
| Local Python tests pass with no unexplained skips | ✅ 83 passed, 0 skipped |
| OPA Rego tests pass | ✅ 4/4 in the pinned image |
| Private ECS deployment and live IdP positive/negative tests pass | ✅ B3 (in-VPC, real Cognito tokens) |
| TLS proves both hops | ⚠️ Client → proxy: positive and negative proven. Gateway → bank: proven positive only (successful HTTPS calls with the pinned CA); no negative test was run on that hop |
| Legacy MCP bypass removed | ✅ |
| Logs correlate without secrets | ⚠️ No secrets ✅; correlation breaks between proxy and backend (B3-F5) |
| Human-signed security evidence report completed | ⏳ Pending reviewer sign-off below |

## Declarations

- [x] No real customer/account data or financial ledger writes used.
- [x] No secrets, tokens, private keys or account balances beyond synthetic examples included in submitted evidence.
- [x] OPA CLI, live IdP integration, AWS network and TLS results separately distinguished from local mocks (see Evidence sources).
- [ ] Reviewer approval / date: ______________________
