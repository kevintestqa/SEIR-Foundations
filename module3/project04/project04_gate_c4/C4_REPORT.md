# Project 04 Gate C4 Report — ECS Fargate + LangGraph PostgreSQL checkpoint recovery

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-21 (session started 2026-12-20) |
| AWS account / region | `4615…7802` (redacted) / us-east-1, IAM user `Cloud` |
| Stacks | `seir-m3-lab03-gate02` (VPC, subnets, cluster), `seir-m3-project04-c4` |
| Repository baseline | `project04` branch at `b14c959` |
| Image | `seir-m3-project04-c4@sha256:b2d16b8cd74a84021e2b69ce58092958fafe10e2d1ae49bfea6153767246d2bb` (deterministic, CrewAI not installed) |
| Data | Synthetic fixture incident `eb5e6a8c-e025-4515-90be-24130246a9e7` |
| Result | All AWS-measurable definition-of-done items met; the C3 human-review bypass reproduced against the deployed checkpoint database (C4-F1) |

## Scope decision

C4's template takes only the Lab 03 VPC, private subnets and ECS cluster; no C4 script references the A4 or B3 stacks (consistent with C1-F1: the C4 workflow does not call the MCP gateway). B3 was provisioned and validated earlier in this project (`project04_gate_b3/B3_REPORT.md`), so only Lab 03 was brought up for C4. This avoided ~10 minutes and the A4/B3 task costs without changing anything C4 exercises.

## Environment build (`ops/up.sh`, student addition)

| Time (UTC) | Step | Result |
|---|---|---|
| 00:13–00:22 | `up.sh lab03`: deploy, migrate, seed 3 transfers | ✅ balances 982.25 / 517.75 |
| before 00:22 | Local: `pytest -q` **35 passed**; `compileall` OK; `bash -n scripts/*.sh` OK; `build_push.sh` | ✅ image pinned by digest |
| 00:22–00:31 | `up.sh c4`: `deploy.sh` (workflow RDS + task definitions) | ✅ `CREATE_COMPLETE` |
| 00:31 | `run_task.sh provision` (task `d6fbdb621b46…`) | ✅ exit 0, log `WORKFLOW_ROLE_READY` |
| 00:32 | `run_task.sh migrate` (task `dd8ecc7329e3…`) | ✅ exit 0, log `{"status": "CHECKPOINT_SCHEMA_READY"}` |
| 00:33–00:38 | QA `c4_cloud_lifecycle.feature` (10 ECS tasks) | ✅ 6/6 |

Workflow database: PostgreSQL **18.3** (no `EngineVersion` pinned; the ledger runs 16.16), `db.t3.micro`, `PubliclyAccessible: false`, `StorageEncrypted: true`, single-AZ, backup retention 1 day, security group accepting 5432 only from the C4 TaskSG.

## Lifecycle evidence (separate ECS tasks)

| Time (UTC) | Task | Command | Result |
|---|---|---|---|
| 00:33:26 | `9d4563d700cb…` | `start` (concurrent launch 1) | exit 0, `AWAITING_REVIEW`, pending `human_review` |
| 00:33:27 | `4f997b0bc615…` | `start` (concurrent launch 2) | exit 1, `incident already exists; no replay of analysis` |
| 00:34:05 | `3b4ad1433c56…` | `inspect` (different task) | `AWAITING_REVIEW`: state survived task replacement |
| 00:34:48 | `bdd62f5782fd…` | `resume --reject --reviewer instructor` | `REJECTED`, `actions_executed: []` |
| 00:35:27 | `125ffaf51b69…` | `resume --approve` on the closed case | exit 1, `terminal case cannot resume` |
| 00:36:07 | `44a5467ad535…` | `start` again | exit 1, `incident already exists; no replay of analysis` |
| 00:36:46 | `d5116a32e4d7…` | network probe (`python -c`) in the incident task | `{"checkpoint_db": "open", "banking_db": "blocked"}` |
| 00:37:33 | `279028f55f1d…` | graph probe with the runtime credential (C4-F1) | `{"first": "AWAITING_REVIEW", "final": "COMPLETED", "reviewed": false}`, incident `2f294ed1-…` |

**Concurrency caveat:** both `start` tasks were launched together, but Fargate start-up jitter meant the second reached its check after the first had finished, so it was refused by the existence check, not by the PostgreSQL advisory lock. The guard held; the lock path itself was not exercised in this run.

## Definition of done (C4 README, measured in AWS)

| Item | Result | Evidence |
|---|---|---|
| IAM account and resource scope confirmed | ✅ | Every script and the QA suite refuse to run unless `CONFIRM_ACCOUNT_ID` matches STS |
| C4 stack deployed; checkpoint RDS private and encrypted | ✅ | `CREATE_COMPLETE`; `PubliclyAccessible: false`, `StorageEncrypted: true` |
| Provision exits 0; migration outputs `CHECKPOINT_SCHEMA_READY` | ✅ | Tasks `d6fbdb62…`, `dd8ecc73…` |
| Start stops 0 with `AWAITING_REVIEW`; inspect (different ARN) reads the same thread | ✅ | Tasks `9d4563d7…` → `3b4ad143…` |
| Resume stops 0 with `REJECTED` and `actions_executed=[]` | ✅ | Task `bdd62f57…` |
| Terminal resume and duplicate start rejected | ✅ | Tasks `125ffaf5…`, `44a5467a…` (and the concurrent loser `4f997b0b…`) |
| Checkpoint task SG cannot reach banking RDS 5432; runtime task has no master secret | ✅ | Network probe: banking DB blocked, checkpoint DB open (positive control). Task definitions: incident task's only secret is `CHECKPOINT_PASSWORD`; the RDS master secret is referenced only by the provision task |
| Live CrewAI/MCP/OPA integration demonstrated before claiming full integration | ⛔ Not claimed | Deterministic image; C4 has no MCP client (C1-F1) |

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| C4-F1 | **High** | **The C3 review bypass works against the deployed system.** A task running the normal incident task definition (only the `workflow_app` credential) started a new HIGH case, which paused for review, then invoked the graph again on the same thread with evidence severity LOW: final `COMPLETED`, never reviewed. The CLI's existence check and advisory lock are cooperative; anyone who can run the incident task with a command override, or who holds `workflow_app`, can bypass them. | Enforce single start and the review requirement inside the graph and the database (unique start record, review-required floor), and restrict `ecs:RunTask` command overrides on the incident task to operators |
| C4-F2 | Medium | The runtime role `workflow_app` is granted `CREATE` on the schema and runs the migration, so it owns the checkpoint tables and could alter or truncate checkpoint history | Separate a migration role from the runtime role; grant runtime only DML on the checkpoint tables |
| C4-F3 | Medium | Approvals record an asserted reviewer label; IAM controls who can call `RunTask`, but the decision is not bound to an authenticated identity (README limitation 2) | Bind approvals to OIDC identity before any approval authorizes action |
| C4-F4 | Low | No `EngineVersion` pinned: this deployment received PostgreSQL 18.3 while the ledger runs 16.16; avoids the withdrawn-version failure (PR #37) but builds are not reproducible | Pin a supported version and update deliberately |
| C4-F5 | Low | `DeletionPolicy: Snapshot` leaves a billable snapshot after stack deletion and there is no destroy script | `ops/down.sh` deletes the C4 stack before Lab 03 (its RDS and SGs live in the Lab 03 VPC) and removes the snapshot |
| C4-F6 | Info | Refusals surface as Python tracebacks (`raise ValueError(...)`) in CloudWatch rather than structured denial events | Emit structured audit events for start, deny and resume |
| C4-F7 | Info | The advisory lock was not exercised because Fargate jitter serialized the "concurrent" starts | A deterministic lock test needs a delay inside the critical section or local concurrency |

## Cleanup

`ACK_DOWN=yes bash ops/down.sh all`, 00:38–00:53Z, exit 0:

| Step | Result |
|---|---|
| C4 stack | deleted 00:38–00:43Z |
| Final snapshot from `DeletionPolicy: Snapshot` | `seir-m3-project04-c4-snapshot-workflowdb-dzezvo5p2rre` deleted |
| C4 ECR repo | deleted |
| Lab 03 stack, RDS ledger, ECR repo | deleted 00:43–00:53Z |

Leftover sweep: no Project 04 stacks except `seir-m3-project04-identity` (idle cost ~0); RDS instances 0; NAT 0; no `10.83.0.0/16` VPC; ECR holds only the two pre-existing repos; no Project 04 manual snapshots remain. Approximate billable lifetime: Lab 03 ~00:13–00:53Z (≈ 40 min), C4 RDS ~00:22–00:43Z.

## Declarations

- [x] Synthetic data only; no ledger writes; `actions_executed` empty on every lifecycle task.
- [x] No secrets, tokens or passwords in this report or in Git.
- [x] Results are from the deployed AWS stacks; deterministic mode only, no live model or MCP integration claimed.
- [x] The bypass probe used a fresh random incident ID in the student's own sandbox account.
