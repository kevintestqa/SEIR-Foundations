# Project 04 Gate A4 Report — Private ECS Fargate deployment and security validation

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| AWS account / region | `4615…7802` (redacted) / us-east-1, IAM user `Cloud` |
| Stacks | Base `seir-m3-lab03-gate02` (redeployed for this gate), A4 `seir-m3-project04-a4` |
| Repository baseline | `project04` branch at `8c92f7e` (includes upstream PR #40 Cloud Map fix and PR #41 provision fix) |
| Data | Synthetic accounts 1001 / 1002 only |
| Result | **`A4_VERIFICATION_OK`**; 10/10 acceptance criteria met, one with a logging finding (criterion 8) |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`); images built `--platform linux/amd64` for Fargate `X86_64` |
| Docker / AWS CLI | 29.9.3 / v2 |
| Python (local tests, QA suite) | 3.12.15, `~/.venvs/seir-p04`; `pytest-bdd` 9.0.1, `boto3` 1.45.5 |
| Local unit tests | `python -m pytest -q`: **23 passed**; `bash -n scripts/*.sh`: OK |

## Timeline

| Time (UTC) | Step | Result |
|---|---|---|
| ~20:05 | Lab 03 Gate 02 `deploy.sh` (fresh; torn down since 2026-12-06) | ✅ stack complete |
| — | Lab 03 `migrate.sh`; 3 synthetic transfers posted via the ALB | ✅ 1001 = 982.25, 1002 = 517.75 (total 1500.00) |
| — | A4 `deploy.sh`, attempt 1 | ❌ Docker Hub pull failed: expired personal access token (local credential). ECR repos were already created; see A4-F2 |
| — | Removed the two **empty** A4 ECR repos; re-authenticated Docker | — |
| — | A4 `deploy.sh`, attempt 2 | ✅ |
| — | `provision.sh` | ❌ `psycopg.errors.SyntaxError: syntax error at or near "$1"`; see A4-F1 |
| — | Merged upstream PR #41 (fix); `cleanup.sh` then `deploy.sh` to rebuild the immutable bank image | ✅ |
| 20:35 | `provision.sh` | ✅ `READ_ROLE_PROVISIONED`, `READ_ROLE_LEAST_PRIVILEGE_OK` |
| 20:37 | `verify.sh` | ✅ both services 1/1, `A4_PRIVATE_MCP_SMOKE_OK`, `A4_VERIFICATION_OK` |
| — | QA suite (`module3/project04/qa`, 38 scenarios) | 37 ✅ / 1 ❌; see A4-F3 |
| — | Forced task replacement of both services, re-ran `verify.sh` | ✅ |
| — | `cleanup.sh` (A4) then `cleanup_aws.sh` (Lab 03) | See Cleanup |

## Stack outputs and images

| Output | Value |
|---|---|
| `ClusterArn` | `seir-m3-lab03-gate02-Cluster-rNxLqs94Tdez` (existing Lab 03 cluster) |
| `McpServiceName` | `seir-m3-project04-a4-McpService-YA9210smeCEb` |
| `BankServiceName` | `seir-m3-project04-a4-BankService-HUSMLfAGtn46` |
| `McpSG` / `BankSG` / `SmokeSG` | `sg-07d5f2dcd7923815d` / `sg-0a54dac04578a4dfe` / `sg-0b535fc6cd26329a2` |
| `PrivateSubnetA` / `B` | `subnet-09c2dcc9a97705cd5` / `subnet-0c92ed84cc8e6c504` |
| `NamespaceName` | `seir.internal` |
| Task definitions | `seir-project04-{mcp,bank-read,read-role-provision,read-role-verify,mcp-smoke}-a4:2` |
| MCP image | `seir-project04-mcp-a4@sha256:b3b03f0a0834970d09aa0ab1a00f0b56b344d748d69398168661fde5873e51ac` |
| Bank image | `seir-project04-bank-a4@sha256:c7ebfd1ac73725e81850e2f934b5a17f9cc4ffed5ba9508ba5cc00c536e706e4` |

## Acceptance criteria

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Stack created without replacing Lab 03; images pinned by digest | ✅ | New stack `seir-m3-project04-a4` with external references only; QA: *Service images are pinned by digest* (mcp, bank), *ECR repositories immutable and scanned* |
| 2 | RDS private; BankSG the only new ingress on 5432 | ✅ | QA: *Only the bank adapter and the legacy Lab 03 app can reach RDS* (sources = {BankSG, Lab 03 task SG}); probe from McpSG: `database:5432 blocked` |
| 3 | Gateway accepts 8000 only from SmokeSG; bank accepts 8765 only from McpSG | ✅ | QA: *Each A4 security group accepts only its intended caller*; probes: Lab 03 task SG → `mcp:8000 blocked`, `bank-read:8765 blocked`; SmokeSG → `bank-read:8765 blocked` |
| 4 | No internet-facing ALB or public IP for A4; no IGW route on task subnets | ✅ | QA: *A4 tasks are not reachable from the internet* (no ENI association, no `igw-` route), *A4 adds no load balancer* (only the legacy Lab 03 ALB in the VPC) |
| 5 | Distinct IAM roles and secret access per task | ✅ | QA IAM simulation, 18/18: gateway exec role reads only `SharedToken`; bank exec role reads token, reader and cursor, not admin; provision exec role reads reader and admin only; both task roles denied `GetSecretValue`, `rds-db:connect`, `ecs:RunTask`. See A4-F5. |
| 6 | Reader is SELECT-only; no write access; no `ledger_entries` | ✅ | `READ_ROLE_LEAST_PRIVILEGE_OK` from the verify task (asserts no INSERT/UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER, no `ledger_entries` SELECT), run 3 times including after task replacement |
| 7 | MCP client lists exactly two read tools and reads synthetic data | ✅ | `A4_PRIVATE_MCP_SMOKE_OK`; QA probe from SmokeSG: tools = `get_account_summary, get_transaction_history`, `get_account_summary(1001)` ok, `account_id=-5` error, `limit=51` error, `transfer_funds` error |
| 8 | CloudWatch records correlated typed events with no secrets or full payloads | ⚠️ | Audit events present in both groups; gateway and bank events share `correlation_id` (`417a69a1-…`); strict 10-field schema; **0** occurrences of any A4 secret value. **But** gateway logs contain internal request URLs with account numbers and query strings (A4-F3). |
| 9 | Task replacement leaves balances unchanged; role still read-only | ✅ | `--force-new-deployment` on both services (bank `f7d97e29` → `509f69a1`, MCP `e496b647` → `da9d91eb`); balances 982.25 / 517.75 before and after; `verify.sh` re-run: `A4_VERIFICATION_OK` |
| 10 | Outputs, task results, logs and failures recorded | ✅ | This report |

## QA suite results (student addition)

`module3/project04/qa`: executable Gherkin (pytest-bdd) against the deployed stacks. **37 passed, 1 failed** in 2 min 55 s.

| Feature | Scenarios | Result |
|---|---|---|
| Network boundaries | 7 | ✅ 7/7 |
| IAM least privilege | 18 | ✅ 18/18 |
| Task definitions | 6 | ✅ 6/6 |
| In-VPC reachability (3 Fargate probes) | 3 | ✅ 3/3 |
| Audit trail | 4 | 3 ✅ / 1 ❌ (*Logs contain no secrets or request details*: secret check passed, request-detail check found 2 lines) |

In-VPC probe results (each probe exited 0):

| Probe position | Check | Expected | Got |
|---|---|---|---|
| McpSG (gateway's position) | HTTP bank-read `/internal/v1/accounts/1001`, no token | 403 | 403 ✅ (positive control: reachable, auth enforced) |
| McpSG | TCP database:5432 | blocked | blocked ✅ |
| SmokeSG | TCP mcp:8000 | open | open ✅ (positive control) |
| SmokeSG | TCP bank-read:8765 | blocked | blocked ✅ |
| SmokeSG | TCP database:5432 | blocked | blocked ✅ |
| SmokeSG | MCP tool list | two read tools | two read tools ✅ |
| SmokeSG | `get_account_summary(1001)` | ok | ok ✅ |
| SmokeSG | `get_account_summary(-5)` | error | error ✅ |
| SmokeSG | `get_transaction_history(1001, limit=51)` | error | error ✅ |
| SmokeSG | `transfer_funds(...)` (nonexistent) | error | error ✅ |
| Lab 03 task SG (other VPC workload) | TCP database:5432 | open | open ✅ (positive control) |
| Lab 03 task SG | TCP mcp:8000 | blocked | blocked ✅ |
| Lab 03 task SG | TCP bank-read:8765 | blocked | blocked ✅ |

The suite initially failed 38/38 at collection (pytest-bdd 8.1 incompatible with pytest 9.2); upgraded to pytest-bdd 9.0.1 and pinned in `qa/requirements.txt`.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| A4-F1 | High (pre-fix) | `deployment/provision_role.py` passed the reader password as a bind parameter in `CREATE ROLE ... PASSWORD %s`. PostgreSQL rejects parameters in utility statements, so the provision task always failed. Unit tests mock the DB and could not catch it. | Fixed upstream in PR #41 (`sql.Literal`). Because ECR tags are immutable, the fix required `cleanup.sh` and a full redeploy. |
| A4-F2 | Low | `deploy.sh` is not rerunnable after a failure: it creates both ECR repositories before building, and its own existence guard then blocks the retry | Removed the two empty repos manually. Suggest creating repos after a successful build, or tolerating empty pre-existing repos. |
| A4-F3 | Medium | `logging.basicConfig(level=INFO)` in `serve_mcp.py` (the fix for A3-F1) also enables httpx's INFO logger, which writes every internal request URL to the gateway log group, e.g. `GET http://bank-read.seir.internal:8765/internal/v1/accounts/1001/transactions?limit=2`. Account numbers and query strings (including any pagination cursor) reach CloudWatch. No secrets leaked. | Found by the QA suite. Fix: `logging.getLogger("httpx").setLevel(logging.WARNING)` in `serve_mcp.py`, or configure only `seir.security.audit` at INFO. |
| A4-F4 | Low | Gateway `allow` events still log `duration_ms: 0` (A3-F3 unchanged); the bank event for the same call shows 48 ms | Latency metrics from gateway events remain unusable |
| A4-F5 | Low | The smoke task reuses `McpExecutionRole` (can read `SharedToken`) and the verify task reuses `BankExecutionRole` (can read token and cursor key); neither needs those | Dedicated execution roles per one-off task |
| A4-F6 | Medium (accepted) | Gateway → bank is plaintext HTTP with a shared bootstrap token, and MCP clients are not authenticated; access relies on security groups | Documented Gate A compromise; replaced by TLS, OIDC and OPA in Gate B |

Resolved from earlier gates: **A3-F1** (audit events now reach CloudWatch) and **A3-F5** (bank adapter runs with `access_log=False`), though A4-F3 is a new path for the same class of leak.

## Cleanup

| Step | Command | Result |
|---|---|---|
| A4 | `ACK_DELETE_A4=yes ACK_READER_ROLE_PERSISTS=yes bash scripts/cleanup.sh` | ✅ 20:47–20:51Z: stack and both A4 ECR repos deleted |
| Lab 03 | `ACK_PERMANENT_DELETE=yes bash scripts/cleanup_aws.sh` | ✅ 20:51–21:00Z: `Cleanup complete.` |

Leftover sweep (us-east-1, after cleanup):

| Resource | Result |
|---|---|
| Stacks `seir-m3-project04-a4`, `seir-m3-lab03-gate02` | do not exist |
| RDS instances, NAT gateways, load balancers, Elastic IPs | none |
| `10.83.0.0/16` VPC | none |
| Cloud Map namespaces | none (`seir.internal` removed) |
| ECR | only `ecs-agent-classroom` and `seir-cobol-finance`, which predate Lab 03 |
| ECS clusters | only the empty `seir-module3` (pre-existing, no cost) |

Approximate billable lifetime: Lab 03 base ~20:05–21:00Z (≈ 55 min); A4 services ~20:30–20:51Z. The `seir_bank_reader` role was created in the Lab 03 RDS instance and was deleted with it (no snapshot, by design). Gate B3 requires both stacks again and will redeploy them.

## Declarations

- [x] Synthetic data only; no real account data, PII or production systems.
- [x] No secrets, tokens or passwords in this report or in Git; secret values were compared in memory only.
- [x] Results are from the deployed AWS stacks, not only local tests or template parsing.
- [x] No course files modified locally; the provision fix came from upstream PR #41.
- [x] No ledger writes through MCP; seed transfers made through the Lab 03 API.
