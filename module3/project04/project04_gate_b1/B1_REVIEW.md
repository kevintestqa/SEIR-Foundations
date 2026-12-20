# Project 04 Gate B1 Review — OAuth/OIDC identity architecture

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Architecture review only. No code, no AWS resources. |
| Reviewed | `project04_gate_b1/architecture.md` (course-provided) |
| Checked against | Gate A4 as deployed and verified (`project04_gate_a4/A4_REPORT.md`), Gate B2 code (`b2/identity.py`, `b2/proxy.py`, `b2/contracts.py`, `policies/banking.rego`, tests) and the Gate B3 README |
| Jira | M3-4 (Gate B epic), M3-11 (B1 story) |

## 1. Baseline verification

B1 describes its starting point as Gate A4. Each claim was checked against the A4 deployment.

| B1 claim | Evidence | Result |
|---|---|---|
| A4 is a private ECS gateway on 8000 and a bank read adapter on 8765 | A4 template and QA suite: McpSG ingress `tcp/8000` from SmokeSG only, BankSG `tcp/8765` from McpSG only | ✅ |
| A4 uses private Cloud Map routing | `mcp.seir.internal`, `bank-read.seir.internal` (ADR-007, A1) | ✅ |
| A4 uses a shared bootstrap service credential that Gate B must replace | `SharedToken` secret injected as `BANK_READ_TOKEN` into both services (A4 IAM simulation) | ✅ |
| MCP clients are not authenticated in A4 | A4 relies on SmokeSG; A4-F6 | ✅ |
| The Lab 03 public HTTP ALB and unauthenticated account endpoint remain legacy surfaces | Lab 03 `GET /v1/accounts/{id}` reachable from the allowlisted IP (used to seed A4) | ✅ |

## 2. Decision — identity provider

**Decision: Amazon Cognito user pool (Essentials plan), client-credentials (M2M) grant, with a version-3 pre token generation Lambda.**

B1 says to select an instructor-managed IdP without hardcoding a provider. No class IdP was provided. Cognito and Microsoft Entra ID were compared against the claims B2's verifier and policy actually require (`b2/identity.py:44-60`, `policies/banking.rego`):

| Required by B2 | Cognito | Entra ID |
|---|---|---|
| RS256, `iss`, `sub`, `exp`, `iat`, `nbf` | ✅ | ✅ |
| `aud` equal to a dedicated audience | ⚠️ Not in access tokens by default; the Lambda can add `aud`, but **its value must equal the app client ID** (AWS pre token generation docs, footnote 4) | ✅ Real resource audience per app registration (e.g. `api://…`) |
| `scope` string containing `banking:read` | ⚠️ Resource-server scopes are prefixed (`<identifier>/banking:read`); add a bare scope via `scopesToAdd` or adjust the policy (to verify in B2/B3) | ❌ App-only tokens carry no scope claim; permissions arrive in `roles` |
| `roles` list | ✅ Lambda `claimsToAddOrOverride` | ✅ App roles, native |
| `account_ids` list of integers | ✅ Lambda (V2/V3 events support arrays) | ❌ Requires claims mapping with custom signing keys, or moving grants into OPA data |
| `client_id` or `azp` | ✅ | ✅ (`azp`) |
| Fit with course code | One small Lambda, possibly one policy line | Verifier and policy changes that B3 and B4 inherit |
| Lifecycle | In the AWS account; can be created and deleted with stacks | Tenant-level; persists across teardowns |
| Cost | Essentials plan plus M2M token charges (to be confirmed before B3) | Free tier sufficient |

Cognito was chosen because it satisfies the course code with the least change. Entra is the stronger OAuth design (named resource audiences) and is noted as a possible portfolio variant after the lab.

### Planned Cognito design (implemented in B3)

| Element | Plan |
|---|---|
| User pool | Essentials feature plan; Cognito domain for the `/oauth2/token` endpoint |
| Issuer | `https://cognito-idp.us-east-1.amazonaws.com/<user-pool-id>` |
| JWKS | `<issuer>/.well-known/jwks.json`, public HTTPS, reached from the VPC through the existing NAT |
| Resource server | Identifier for the MCP gateway; custom scope `banking:read` |
| App client A: `seir-b3-observer` | Confidential, client-credentials only. Lambda adds `aud = <client A id>`, `roles = ["ledger_observer"]`, `account_ids = [1001]` |
| App client B: `seir-b3-other` | Confidential, client-credentials only. Its tokens carry `aud = <client B id>`, so the gateway rejects them: a natural *wrong audience* test with a genuinely signed token |
| Gateway config | `MCP_ISSUER`, `MCP_JWKS_URL`, `MCP_AUDIENCE = <client A id>` |
| Account scope test | Client A requesting account 9999 (not in `account_ids`) → OPA deny 403 |
| Client secrets | Secrets Manager; never in Git or logs |

## 3. Identity planes (as they will exist after B3)

| Plane | Credential | Verified by | Matches B1? |
|---|---|---|---|
| MCP client → gateway | Cognito M2M access token, sent on every HTTP request | Gateway: signature, `iss`, `aud`, `exp`, `nbf` (30 s leeway), RS256 only, then OPA | ✅ |
| Gateway → OPA | Loopback REST inside the gateway task | Network isolation; OPA port not exposed by any SG | ✅ for B3 |
| Gateway → bank adapter | **Static shared service token** over HTTPS with a pinned CA (B3 README) | Bank adapter token check | ⚠️ Distinct from the user token (no passthrough), but not the audience-bound workload identity B1 requires. See B1-F2. |
| Bank adapter → RDS | `seir_bank_reader`, SELECT on `accounts` and `transfers` only | PostgreSQL grants (proven in A2 and A4) | ✅ |

## 4. Definition of done (B1 §8)

| # | Item | Result | Notes |
|---|---|---|---|
| 1 | Identity and trust-boundary diagram reviewed | ✅ | B1 §2 diagram matches the B2 proxy flow: JWT → strict contract → OPA → loopback MCPServer → bank |
| 2 | IdP selected with *separate* resource audiences | ⚠️ | Cognito selected (§2). Audiences are per app client, not per resource. The bank adapter does not validate JWTs in B3, so a second resource audience has no consumer yet. See B1-F1. |
| 3 | Access token rules and discovery endpoints specified | ✅ | RS256 pinned; `iss`, `sub`, `aud`, `exp`, `iat`, `nbf` required; 30 s leeway; ID tokens rejected; JWKS from the configured issuer only; `/.well-known/oauth-protected-resource` served by the B2 proxy. See B1-F3. |
| 4 | Gateway-to-bank identity distinct; passthrough forbidden | ⚠️ | Passthrough is designed out (the proxy never forwards `Authorization`), but the replacement is a shared secret. No B2 test asserts the absence of passthrough. See B1-F2, B1-F4. |
| 5 | Account-level authorization at both gateway and adapter | ⚠️ | Gateway: OPA `input.request.account_id in input.principal.account_ids`. Adapter: no per-account check is possible with a shared service token (B1 §5 says the same). |
| 6 | Pydantic contracts and audit fields approved | ⚠️ | `Principal`, `ToolRequest`, `AuthorizationInput`, `Decision` are strict (`extra="forbid"`), but simpler than B1 §4. See B1-F5. |
| 7 | Known A4 shortcomings documented; no unsupported production claims | ✅ | A4-F1 to A4-F6 recorded; B3 README explicitly disclaims production PKI and mTLS |
| 8 | B2 negative test matrix ready | ✅ | §5 below; gaps listed in B1-F4 |

## 5. Threat model to B2 test matrix

| B1 threat (§6) | B2 test(s) | Covered |
|---|---|---|
| Valid JWT, wrong audience | `test_wrong_audience` | ✅ |
| Wrong issuer | `test_wrong_issuer` | ✅ |
| Expired / not-yet-valid | `test_expired`, `test_future_nbf` | ✅ |
| `alg=none` or other algorithm | `test_wrong_alg` | ✅ |
| Forged signature (attacker key, valid-looking claims) | — | ❌ |
| ID token presented as access token | `test_id_token_explicitly_rejected` | ✅ |
| Missing token / missing client identity / malformed roles | `test_missing_token`, `test_missing_client_identity_rejected`, `test_malformed_roles_rejected` | ✅ |
| Role claimed via tool text or prompt | `test_role_spoof` | ✅ |
| Valid principal, another account | `test_other_account`; Rego `test_different_account` | ✅ |
| Missing scope | `test_missing_scope`; Rego `test_missing_scope` | ✅ |
| Unknown or mutating tool | `test_unknown_tool`; Rego `test_unknown_tool` | ✅ |
| Malformed or extra-field payloads, batch requests, GET on `/mcp` | `test_bad_payload`, `test_pydantic_extra`, `test_batch_disallowed`, `test_get_not_allowed` | ✅ |
| OPA unavailable / undefined / malformed result | `test_opa_outage_fails_closed`, `test_opa_undefined_fails_closed`, `test_opa_list_response_fails_closed` | ✅ |
| Token passed to the downstream service | — | ❌ (B4 learning outcome 4) |
| Replay / rate limiting | — | ❌ (not implemented anywhere) |
| Token or credential leakage in logs | — | ❌ in B2 (A3/A4 audit checks exist) |
| Policy decision tampering | — | ❌ (B3 versioned bundles) |

Totals: 22 Python tests and 4 Rego tests; 12 of 17 threat rows covered.

## 6. Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| B1-F1 | Medium | With Cognito, the access-token audience can only be the app client ID. There is no named resource audience, `MCP_AUDIENCE` becomes a client ID (so the single-audience verifier accepts exactly one client), and `/.well-known/oauth-protected-resource` would advertise a client ID as its `resource` instead of a URL (RFC 9728). | Accepted for the lab. Supporting more clients needs a verifier that accepts an allowlist. Entra noted as the alternative. |
| B1-F2 | Medium | B1 requires an audience-bound workload identity for gateway → bank. B3 implements a static shared service token over pinned-CA TLS (stated in the B3 README). | Passthrough is still prevented. Track as a hardening item after B3. |
| B1-F3 | Low | The 401 `WWW-Authenticate` header (`b2/proxy.py:60,64`) omits the `resource_metadata` parameter, so MCP clients cannot discover the protected resource metadata as the MCP authorization spec describes | Add `resource_metadata="<https resource>/.well-known/oauth-protected-resource"` in B3 |
| B1-F4 | Medium | Negative-test gaps against B1's own threat table: forged signature, token passthrough, log leakage, replay/rate limiting, policy tampering. Rate limiting (also promised in A1) is not implemented in any gate. | Cover forged signature and passthrough in B4 and the `project04/qa` suite; record rate limiting as an open control |
| B1-F5 | Low | B2 contracts are simpler than B1 §4: `Principal` has no `audience`, `tenant_id` or `token_id_hash`; `Decision` has only `allow` and `reason` (no `decision_id`, `policy_version` or `correlation_id`) | Limits audit evidence (which policy version decided what); revisit for Gate D evidence |
| B1-F6 | Low | Cognito scope naming (`<identifier>/banking:read`) does not match the policy's bare `banking:read` | Resolve in B3: `scopesToAdd` in the Lambda (to verify) or a one-line policy change |
| B1-F7 | Info | B1 suggests ECS Service Connect TLS with AWS Private CA; B3 uses its own short-lived CA instead | Consistent with the ADR-007 cost reasoning in A1 |

## 7. Outcome

Gate B1 architecture **accepted** with Cognito as the identity provider. B1-F1 and B1-F2 are known design limits for the lab; B1-F3, B1-F4 and B1-F6 carry into B2–B4 as concrete work. Next: Gate B2 (JWT verification and OPA policy, local, no AWS).
