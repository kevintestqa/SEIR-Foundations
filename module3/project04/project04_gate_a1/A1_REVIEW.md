# Project 04 Gate A1 Review — Secure Banking MCP Gateway architecture

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Architecture review only. No code, no AWS resources. |
| Reviewed | `project04_gate_a1/architecture.md` (course-provided) |
| Upstream baseline | BalericaAI `main` at `9d8d49d` (includes PR #38 layout cleanup and PR #40 Cloud Map fix) |
| Checked against | Lab 03 Gate 04 code (`app/main.py`, `app/ledger.py`, `db/001_schema.sql`, `infra/gate02.yaml`) and the Gate A4 template (`project04_gate_a4/infra/a4.yaml`) |
| Jira | M3-3 (Gate A epic), M3-7 (A1 story) |

## 1. Baseline verification

A1 §2 makes claims about the existing Lab 03 service. Each was checked in the repository.

| A1 claim | Evidence | Result |
|---|---|---|
| `GET /v1/accounts/{account_id}` has no application authentication | `app/ledger.py:71`. There is no auth dependency, token or header check anywhere in `app/`. The module docstring reads "not an authenticated banking API". | ✅ |
| The same service exposes a write route | `POST /v1/transfers` at `app/ledger.py:87` | ✅ |
| COBOL routes `/ready`, `/v1/interest`, `/v1/loan-payment`, `/v1/transfer/validate` | `app/main.py:124–153` | ✅ |
| The Lab 03 ALB is internet-facing and HTTP-only | `infra/gate02.yaml:193` `Scheme: internet-facing`, listener `Port: 80` / `Protocol: HTTP` (lines 212–213), ingress restricted to `AllowedCidr` | ✅ |
| Tables `accounts`, `transfers`, `ledger_entries` | `db/001_schema.sql` lines 4, 11, 19 | ✅ |
| No transaction-history endpoint exists yet | No such route in `app/`. A2 must add one in the new read adapter. | ✅ |

**Conclusion:** the existing API is unsuitable as an MCP backend. It is unauthenticated and shares a listener with a money-moving route. That is the reason for the separate SELECT-only read adapter (Option A / ADR-001).

## 2. ADR-007 decision — internal routing

**Decision: AWS Cloud Map private DNS namespace (`seir.internal`) with ECS service discovery.**

A1 left ADR-007 open between a private internal ALB and ECS Service Connect. The Gate A4 template already implements a third option: plain Cloud Map service discovery (`AWS::ServiceDiscovery::PrivateDnsNamespace` plus two `AWS::ServiceDiscovery::Service` records, `a4.yaml:14–37`, attached via `ServiceRegistries` at lines 285 and 302).

| Option | Cost | Fit for Gate A/B |
|---|---|---|
| **Cloud Map DNS (chosen)** | under $1/mo | Matches A4/B3 templates as shipped. One task per service, so load balancing is not needed. B3 adds application-level HTTPS with a pinned CA. |
| Internal ALB | ~$16+/mo plus LCU | Health checks and L7 routing are unnecessary for one task per service |
| ECS Service Connect | Low, but TLS requires AWS Private CA (~$400/mo per CA) | Envoy sidecar on every task; A1 itself warns about partial configuration |

**Consequences and accepted limits:**

- DNS resolution is not authorization. Any VPC resource can resolve `bank-read.seir.internal`. Access is enforced by security groups (BankSG inbound 8765 only from McpSG) and the bank adapter's service token.
- Cloud Map provides no transport encryption. The A4 hop is plaintext HTTP, opt-in only via `BANK_READ_ALLOW_INTERNAL_HTTP=yes` (`gateway/backend.py:36`). It is replaced by HTTPS in B3.
- Records use `TTL: 10`, `MULTIVALUE` and ECS-reported health (`HealthCheckCustomConfig`). After a task replacement a stale IP can persist for about 10 seconds.
- For A-record discovery with `awsvpc`, ECS registers the task ENI IP, so `ServiceRegistries` takes only `RegistryArn`. Supplying `ContainerName`/`ContainerPort` (which only SRV records use) is rejected by ECS and rolls the stack back. Upstream PR #40 removed them from both services.
- Prerequisites: the Lab 03 VPC needs DNS support and hostnames enabled, and no existing `seir.internal` namespace in that VPC.

## 3. Definition of done (A1 §12)

| # | Item | Result | Notes |
|---|---|---|---|
| 1 | Networking option selected | ✅ | Cloud Map (§2 above) |
| 2 | Distinct task roles, security groups and endpoint plan for gateway and bank | ✅ | A1 §9, implemented in A4 (separate task/exec roles, McpSG/BankSG/SmokeSG, distinct DNS names) |
| 3 | Diagram identifies identity, authorization, validation and bank entitlement points | ⚠️ | Points are identified, but **per-account entitlement is not enforceable in Gate A**. A shared service token cannot authorize individual accounts (B1 §5 says the same). Deferred to Gate B. |
| 4 | Two tool contracts with bounded retrieval; history endpoint tracked | ✅ | A1 §5: `get_account_summary`, `get_transaction_history` (limit 1–100, opaque cursor, time window) |
| 5 | Unauthenticated MCP use and direct RDS reachability disallowed by design | ⚠️ | RDS: ✅ (no gateway SG ingress on 5432, no DB secret in the gateway task). MCP: A4 has **no client authentication**, only an SG allowlist to the smoke task. A1 §7 itself says "an IP allowlist alone is not full authentication". Accepted classroom gap until B2/B3. |
| 6 | Upgrade path from bootstrap controls to OIDC/OPA | ✅ | A1 §7 and B1 |
| 7 | Negative tests documented (malformed input, unauthorized account, forged identity, prompt injection, outage) | ✅ | A1 §8 threat table |
| 8 | Evidence plan captures IDs and decisions without secrets | ✅ | A1 §10 |
| 9 | No existing financial write endpoint changed or exposed | ✅ | The architecture is additive. Note: the legacy Lab 03 ALB still exposes `POST /v1/transfers` to its `/32` allowlist, which is pre-existing and outside A1. |

## 4. Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| A1-F1 | Low | ADR-007 lists ALB vs Service Connect, but A4 implements Cloud Map DNS | Resolved by the §2 decision |
| A1-F2 | Medium | A1 §7 calls for TLS and workload identity rather than shared bearer tokens; A4 uses a shared token over plaintext HTTP inside the VPC | Accepted training compromise (stated in the A4 README); remediated in B3 |
| A1-F3 | Medium | No per-account entitlement in Gate A (DoD #3) | Deferred to B2 (OPA account grants) and adapter defense in depth |
| A1-F4 | Low | A1 topology shows two MCP tasks across AZs; A4 runs one task per service | Acceptable for a lab; no HA claim made |
| A1-F5 | Info | A1 "Proposed destination" path (`project04_secure_mcp/gate_a1/`) differs from the repo layout (`project04/project04_gate_a1/`) | Cosmetic |
| A1-F6 | High (pre-fix) | The A4 template as first published set `ContainerPort` on A-record `ServiceRegistries`; ECS rejects this and the A4 stack would roll back | Fixed upstream in PR #40 (`2380939`) before deployment; baseline above includes it |

## 5. Outcome

Gate A1 architecture **accepted** with ADR-007 resolved as Cloud Map. Findings A1-F2 and A1-F3 are known Gate A limits with planned remediation in Gate B. Next: Gate A2 (two read-only MCP tools over stdio plus the private read adapter, local only).
