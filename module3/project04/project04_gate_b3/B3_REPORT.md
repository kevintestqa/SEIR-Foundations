# Project 04 Gate B3 Report — Private ECS identity enforcement, OPA and TLS

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| AWS account / region | `4615…7802` (redacted) / us-east-1 |
| Stacks | `seir-m3-lab03-gate02`, `seir-m3-project04-a4`, `seir-m3-project04-identity` (Cognito), `seir-m3-project04-b3`, `seir-m3-project04-qa-b3-probe` (test client) |
| Repository baseline | `project04` branch at `33ac9e2` plus the logging fix in this report |
| Identity provider | Amazon Cognito M2M (B1 decision; `module3/project04/identity/`) |
| Data | Synthetic accounts 1001 / 1002 only |
| Result | **All B3 definition-of-done items met.** Required four course-file fixes before deployment and one after (B3-F1 to B3-F4). |

## Environment build

The environment was built from nothing with the new spin-up script (`module3/project04/ops/up.sh`, student addition), which wraps the course scripts in dependency order.

| Time (UTC) | Step | Result |
|---|---|---|
| 21:22 | `ops/up.sh a4`: Lab 03 deploy, migrate, seed 3 transfers | ✅ balances 982.25 / 517.75 |
| 21:31 | A4 deploy, provision reader role, verify | ✅ `A4_VERIFICATION_OK` at 21:37 |
| 21:38 | `ops/up.sh b3`: identity (already up), 7-day TLS secret, B3 `deploy.sh` | ✅ stack complete at 21:43 (first attempt) |
| 21:43 | B3 `run_negative_smoke.sh` | ✅ exit 0 (`B3_NEGATIVE_SMOKE_OK`) |
| 21:43 | QA probe task definition stack | ✅ |
| ~21:45 | QA in-VPC probes (positive, TLS, ports, gateway position) | ✅ 4/4 scenarios, 18/18 checks |
| ~21:48 | `retire_legacy_a4.sh` (after positive and negative passed), `verify.sh` | ✅ A4 MCP scaled to 0; "Infrastructure and legacy retirement checks passed." |
| ~21:48 | QA audit scenario | ❌ 3 httpx URL lines in the gateway log group (B3-F4) |
| 21:49–21:52 | Logging fix, gateway image rebuilt (`b3-logfix-214937`), B3 stack updated (task definition rev 2) | ✅ |
| ~21:53 | Positive scenario re-run, then audit and legacy scenarios on post-fix logs only | ✅ 3/3 |

## Course-file changes (student)

| File | Change | Why |
|---|---|---|
| `infra/b3.yaml` | Removed `ContainerName`/`ContainerPort` from both A-record `ServiceRegistries` | Same defect upstream fixed for A4 in PR #40; ECS rejects it and the stack rolls back (B3-F1) |
| `Dockerfile.opa` | `--log-level=warn` → `--log-level=error` | OPA 1.10.1 rejects `warn` and exits; the gateway task would fail closed on every call (B3-F2, found in B2) |
| `b3/audit_logging.py` (new), `b3/serve_proxy.py`, `b3/serve_mcp_private.py`, `b3/serve_bank_tls.py` | Each entrypoint calls `configure_audit_logging()`: audit loggers (`seir.security.audit`, `gate_b2`) at INFO to stdout; `httpx`/`httpcore` pinned at WARNING | No entrypoint configured logging, so all three audit streams were dropped (B3-F3); the httpx pin was added after deployment (B3-F4) |
| `b2/identity.py`, `tests/test_b2.py` (B3 copies) | `nbf` validated when present instead of required; regression test | Cognito M2M tokens have no `nbf` (B2-F1) |

Local verification before AWS: `pytest` **58 passed** (after installing PyYAML, B3-F6); `bash -n scripts/*.sh` OK; all three images built; `opa test /policies -v` inside the OPA image **4/4**; the fixed OPA image stays running with its own `CMD`; gateway and bank images import their entrypoints.

## Positive and negative tests (inside the VPC)

`qa/features/b3_in_vpc_identity.feature` (student addition). Each scenario runs a one-off Fargate task from `qa/infra/b3_probe.yaml`: the B3 gateway image, with Cognito client credentials (identity stack secret) and the B3 lab CA injected by ECS. Tokens are fetched in the task and never printed.

| Probe position | Check | Expected | Got |
|---|---|---|---|
| ClientSG | MCP SDK client, observer token, HTTPS with lab CA: initialize, list tools, summary 1001, history 1001 | ok | ok ✅ |
| ClientSG | observer: `get_account_summary(1001)` | 200 | 200 ✅ |
| ClientSG | observer: `get_account_summary(9999)` | 403 | 403 ✅ |
| ClientSG | observer: `transfer_funds(...)` | 400 | 400 ✅ |
| ClientSG | other client (wrong audience) | 401 | 401 ✅ |
| ClientSG | tampered observer token (`account_ids` += 9999) | 401 | 401 ✅ |
| ClientSG | `alg=none` token | 401 | 401 ✅ |
| ClientSG | no token | 401 | 401 ✅ |
| ClientSG | TLS: lab CA, `mcp-auth.seir-b3.internal` | ok | ok ✅ |
| ClientSG | TLS: public CAs only | rejected | rejected ✅ |
| ClientSG | TLS: lab CA, wrong hostname `wrong.seir-b3.internal` | rejected | rejected ✅ |
| ClientSG | TCP `mcp-auth:8000` (proxy) | open | open ✅ |
| ClientSG | TCP `mcp-auth:8001` (MCP server) | blocked | blocked ✅ |
| ClientSG | TCP `mcp-auth:8181` (OPA) | blocked | blocked ✅ |
| ClientSG | TCP `bank:8765` | blocked | blocked ✅ |
| GatewaySG | TCP `bank:8765` (positive control) | open | open ✅ |
| GatewaySG | TCP RDS `:5432` | blocked | blocked ✅ |

Plus: *the legacy A4 MCP listener is retired* (desired 0, running 0) ✅ and *the B3 audit trail is complete and leak-free* ✅ (after B3-F4).

## Definition of done (B3 README)

| Item | Result | Evidence |
|---|---|---|
| B3 Bank and Gateway services desired/running ≥ 1; no public IP, no ALB | ✅ | `verify.sh`: both services desired 1 / running 1, ACTIVE. The B3 template creates no load balancer; tasks run with `AssignPublicIp: DISABLED` |
| Only proxy port 8000 reachable from ClientSG; 8001 and 8181 have no ingress | ✅ | Probe: 8000 open, 8001 and 8181 blocked; GatewaySG's only ingress is `IngressProxy` (8000 from ClientSG) |
| Both hops use hostname-verified TLS; cert valid | ✅ | Client hop: chain and hostname checks above. Gateway → bank: HTTPS to `bank.seir-b3.internal` with the pinned CA (`BANK_READ_CA_PEM`); the successful tool calls prove that hop validated. The 7-day CA is torn down with B3. |
| Gateway has no DB credentials and no direct RDS access | ✅ | Gateway task secrets: `BANK_READ_TOKEN`, CA, proxy cert and key only; probe from GatewaySG: RDS 5432 blocked |
| Bank adapter uses SELECT-only DB identity | ✅ | Same `seir_bank_reader` role: A4 `provision.sh` and `verify.sh` → `READ_ROLE_LEAST_PRIVILEGE_OK` |
| Real issuer JWT valid path succeeds; wrong audience, forged role, expired, out-of-scope fail | ✅ | Probe: observer 200; 9999 → 403; other (wrong aud), tampered, alg=none, none → 401. Expired: mocked `test_expired` (Cognito's minimum token lifetime is 5 minutes) |
| OPA outage gives deny/unavailable, never allow | ✅ (local) | Proven live in B2 (OPA stopped → 503). In ECS, OPA is an essential sidecar: if it stops, the whole task stops, so no allow path exists. |
| No user bearer token forwarded to the bank | ✅ | `b2/proxy.py:120-123` forwards a fixed header set without `Authorization`; the gateway → bank call uses the separate service token |
| A4 legacy MCP service has zero running tasks | ✅ | `retire_legacy_a4.sh`, `verify.sh`, QA legacy scenario |
| Audit logs include correlation IDs and omit secrets, tokens, response bodies | ✅ (after fix) | Post-fix audit scenario: proxy allow and deny events present, bank audit events present, 0 occurrences of A4 secrets, Cognito client secrets, `PRIVATE KEY`, `eyJ`, `cursor=` or internal URLs. See B3-F5 for correlation. |

Audit evidence (post-fix, 6-minute window): 12 proxy events covering `allow/OK`, `deny/INVALID_INPUT`, `deny/POLICY_DENY` and `deny/UNAUTHORIZED`; 3 gateway (`mcp_gateway`) and 3 bank (`bank_read`) audit events.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| B3-F1 | High (pre-fix) | `infra/b3.yaml` repeats the A4 `ServiceRegistries` defect (`ContainerPort` on A records) that upstream fixed for A4 in PR #40 | Fixed before deployment; the stack created on the first attempt |
| B3-F2 | High (pre-fix) | `Dockerfile.opa` passes `--log-level=warn`, which OPA 1.10.1 rejects; the sidecar would exit and every call would return 503 | Fixed; verified the image stays running |
| B3-F3 | Medium (pre-fix) | None of the three B3 entrypoints configured logging, so proxy, gateway and bank audit events were all dropped (A3-F1 regression; A4 had fixed it) | Fixed with audit-only logging configuration |
| B3-F4 | Medium (fixed live) | **The MCP SDK configures the root logger at INFO** when `gateway.server` is imported (`MCPServer(log_level="INFO")` default calls `configure_logging()`), so httpx request lines with internal URLs and account numbers reached CloudWatch. My first fix assumed the root logger stayed at WARNING; the QA audit scenario caught it. This is also the real root cause of A4-F3. | Pinned `httpx`/`httpcore` at WARNING after the import; rebuilt the gateway image and updated the stack; re-verified on fresh traffic |
| B3-F5 | Medium | **End-to-end correlation breaks at the proxy.** Proxy correlation IDs appear in 0 of 3 gateway and bank events; gateway → bank IDs match 3 of 3. The proxy sends `x-correlation-id` to the MCP server, but tool code cannot read HTTP headers, so the gateway backend mints a new ID. | Investigations must join proxy and backend events by time. Fix candidate: pass the proxy ID through MCP request metadata. Relevant to Gate D evidence. |
| B3-F6 | Low | `tests/test_b3_stack.py` imports `yaml`, but PyYAML is not in `requirements.txt`, so the suite fails at collection in a fresh environment | Add `pyyaml` to requirements |
| B3-F7 | Low | B3 ships a stale copy of `infra/a4.yaml` that still contains the PR #40 defect; no B3 script uses it | Remove or sync it |
| B3-F8 | Low | B3's cleanup keeps the TLS secret and ECR repositories while its deploy and TLS scripts refuse to run if they exist, so a teardown then redeploy fails | Handled by `ops/down.sh`, which removes both |
| B3-F9 | Info | B1-F2 confirmed in deployment: gateway → bank still authenticates with A4's static shared token over pinned-CA TLS (no workload identity, no mTLS), as the README states | Hardening item beyond the lab |

## Cost

Hourly-billed resources ran ~21:22–22:12Z (≈ 50 min of Lab 03; B3 ~21:43–21:56Z). B3 adds two Fargate tasks (gateway 1 vCPU / 2 GB) and Cloud Map; Cognito costs only per M2M token.

## B4 evidence captured while B3 was up

`project04_gate_b4/scripts/b4_verify_aws_readonly.sh` (read-only) exited 0: Gateway and Bank services desired/running `1 1`; A4 MCP service count zero. Its security-group output prints `Egress: IpPermissions`, i.e. the ingress rules twice (identical in all three groups); recorded for the B4 report.

## Cleanup

`ACK_DOWN=yes bash ops/down.sh all` (student script), 21:55–22:12Z, exit 0:

| Step | Result |
|---|---|
| QA probe stack | deleted |
| B3 stack (`scripts/cleanup.sh`) | deleted |
| B3 ECR repos (gateway, bank, opa) and TLS secret, which B3 cleanup retains | deleted (secret without recovery window, so the name can be reused) |
| A4 stack and ECR repos (`scripts/cleanup.sh`) | deleted |
| Lab 03 stack, RDS ledger, ECR repo (`scripts/cleanup_aws.sh`) | deleted |

Leftover sweep: no Project 04 stacks except `seir-m3-project04-identity` (kept, idle cost ~0); NAT 0, RDS 0, ALB 0, Elastic IPs 0; no `10.83.0.0/16` VPC; no Cloud Map namespaces; ECR holds only `ecs-agent-classroom` and `seir-cobol-finance` (pre-existing); the only SEIR secret is the identity stack's client credentials.

## Declarations

- [x] Synthetic data only; no real account data, PII or production systems.
- [x] No secrets, tokens, private keys or passwords in this report or in Git.
- [x] Results are from the deployed AWS stacks and in-VPC probes, not only local tests.
- [x] Course files changed only where documented above.
- [x] No ledger writes through MCP; seed transfers made through the Lab 03 API.
