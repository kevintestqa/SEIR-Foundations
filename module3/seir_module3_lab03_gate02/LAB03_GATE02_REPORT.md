# Lab 03 Gate 02 Report — Private RDS PostgreSQL + ECS Fargate synthetic ledger

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-06 |
| AWS account / region | `4615…7802` (redacted) / us-east-1 |
| Caller | IAM user `Cloud` |
| Stack / ECR repo | `seir-m3-lab03-gate02` / `seir-m3-lab03-gate02` (immutable, scan on push) |
| ALB allowlist | `<student-public-ip>/32` (HTTP only) |
| Image | `…/seir-m3-lab03-gate02@sha256:cfed84cf2a7166994824b3297caf5c3d011fd6fb2917c6c23d507e6ce7c61d12` (tag `gate02-20261206215146`) |
| RDS instance | `seir-m3-lab03-gate02-database-s3ypygorxfxt` |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.2.1 on Apple Silicon (`arm64`); image built `--platform linux/amd64` (emulated) for Fargate `X86_64` |
| System Python (`python3`) | 3.15.2 (Homebrew) |
| Python for unit tests | 3.12.15 in the virtual environment `~/.venvs/seir-lab02` (pinned `pydantic-core` has no 3.15 wheel) |
| Docker / AWS CLI | 29.9.3 / 2.38.5 |
| Unit tests | `python -m unittest discover -s tests -v`: **15 tests, OK** (Gate 01 API and ledger contract, plus 3 RDS connection-config tests) |

## Deviation from the course files

| File | Change | Reason |
|---|---|---|
| `infra/gate02.yaml` | `EngineVersion: '16.10'` → `'16.16'` | Pre-deploy check: `describe-db-engine-versions --engine-version 16.10` returned `None`, and `describe-orderable-db-instance-options` returned `Cannot find version 16.10 for postgres`. Available 16.x in us-east-1: 16.11–16.16 (default 16.13). 16.16 was chosen because it matches the PostgreSQL version validated locally in Gate 01 (`PostgreSQL 16.16`) and is the newest 16.x. Deploying unchanged would have failed at the RDS resource after the billable network resources were created, then rolled back. |

No other course files were modified.

## Pre-deploy checks

| Check | Result |
|---|---|
| Account | `4615…7802` |
| Public IP | `<student-public-ip>` |
| `validate-template` | valid (`SEIR M3 Lab03 Gate02 - disposable private RDS + ECS Fargate synthetic ledger`) |
| Existing stack / repo | none (`does not exist` / `RepositoryNotFoundException`) |
| RDS 16.10 | **not available** (see deviation) |

## Deliverables

### 1. Identity and region
Account 4615…7802, region us-east-1, IAM user `Cloud`.

### 2. Immutable image digest and stack resources
Digest `sha256:cfed84cf2a7166994824b3297caf5c3d011fd6fb2917c6c23d507e6ce7c61d12`, deployed by digest (not tag). The stack created **34 resources, all `CREATE_COMPLETE`**:

```text
Alb  AlbSecurityGroup  Cluster  Database  DatabaseSecurityGroup  DbIngress  DbSecret  DbSubnetGroup
IgwAttach  InternetGateway  Listener  LogGroup  NatElasticIp  NatGateway  PrivateAssocA  PrivateAssocB
PrivateDefaultRoute  PrivateRouteTable  PrivateSubnetA  PrivateSubnetB  PublicAssocA  PublicAssocB
PublicDefaultRoute  PublicRouteTable  PublicSubnetA  PublicSubnetB  Service  TargetGroup
TaskDefinition  TaskExecutionRole  TaskIngress  TaskRole  TaskSecurityGroup  Vpc
```

### 3. RDS private access and encryption

| Attribute | Value |
|---|---|
| Status | `available` |
| PubliclyAccessible | **False** |
| StorageEncrypted | **True** |
| Engine / version / class | postgres / 16.16 / db.t3.micro |
| MultiAZ / BackupRetentionPeriod / DeletionProtection | False / 0 / False (lab settings, see Observations) |
| Credentials | Secrets Manager secret `DbSecret-WyC7hVzjZ7wS` (created 2026-12-06T21:52:09Z); value never displayed |

### 4. Security groups: the DB accepts only the ECS task SG on 5432

```json
DB SG=sg-0dff395eb77b11420  Task SG=sg-0fb4f41f0e28e6f5e
[ { "port": 5432, "fromSG": ["sg-0fb4f41f0e28e6f5e"], "fromCIDR": [] } ]
```

One ingress rule, from the task security group only, with no CIDR ranges. Per the template, the task SG accepts 8080 only from the ALB SG, and the ALB SG accepts 80 only from the `/32` above.

### 5. Migration task

| Field | Value |
|---|---|
| Task | `2163a94271be422fa6555e5dde45f22f` (one-off `run-task`, command override `python -m app.migrate`, `CONFIRM_SYNTHETIC_DATABASE=yes`) |
| Final state | `STOPPED`, exit code `0`, `Essential container in task exited` |
| Log | `2026-12-06T21:59:57 SCHEMA_MIGRATION_OK` |

### 6. ECS service and ALB targets

| Check | Result |
|---|---|
| desired / running / pending | 2 / 2 / 0 |
| Targets | `10.83.10.215` healthy (private A), `10.83.11.211` healthy (private B) |
| `verify_aws.sh` | `PASS: ECS two tasks, ALB targets, private RDS and DB-backed API` |

### 7. Transfer, idempotent replay, conservation and task-replacement persistence

`verify_aws.sh` (through the ALB):

```text
PASS: COBOL interest, Postgres readiness, persisted transfer, replay idempotency and balance conservation
Transfer ID: b8cf2a51-ab1f-4cc0-9e42-def3cf85058c Balances: 998.75 501.25
```

Persistence exercise (stop one service task, let ECS replace it):

| | Before (22:03:03Z) | After (22:04:06Z) |
|---|---|---|
| Account 1001 / 1002 | 998.75 / 501.25 | **998.75 / 501.25** |
| Total | 1500.00 | 1500.00 |
| Service tasks | `40095c6a5d4240858724f7ae677217bf`, `e55ceba063344bbcabe47dad6578b6f7` | `6a26b238009c47e08a2ec21c62614ca5` (new), `e55ceba063344bbcabe47dad6578b6f7` (retained) |
| Targets | `10.83.10.215`, `10.83.11.211` | `10.83.10.65` healthy (new, private A), `10.83.11.211` healthy, `10.83.10.215` draining |
| RDS instance | `…-database-s3ypygorxfxt` | same, untouched |

The stop (reason `SEIR Lab03 Gate02 persistence exercise`) returned `DEACTIVATING`, and the service was stable again about 63 s later. The replacement landed in the same AZ as the stopped task.

**Why task replacement does not destroy the data:** the ECS tasks are stateless. Each request opens a connection to RDS, runs its transaction and closes it, so no balance lives in task memory or on task storage, and the root filesystem is read-only. Stopping a task discards a running copy of the code, while the ledger stays on RDS's encrypted storage, which is separate from the tasks. The replacement task received the same `DB_HOST` and an injected `DB_PASSWORD` from its task definition and continued against the same database. What would destroy the data is deleting or replacing the RDS instance. This template sets `DeletionPolicy: Delete`, `UpdateReplacePolicy: Delete` and `BackupRetentionPeriod: 0`, so stack deletion, or an update that forces DB replacement, removes the ledger with no snapshot or backup.

### 8. Cleanup
Done. A CLI sweep shows no leftover Lab 03 resources; see Cleanup below.

## Observations

- **Healthy does not mean usable before migration.** After `deploy.sh`, both tasks passed the ALB check (`/ready` tests COBOL only), even though the database had no tables yet. Account reads would have returned 503 until `migrate.sh` ran. Schema setup is a separate, explicit, verifiable job rather than an app-startup side effect, which avoids two tasks racing to change the schema.
- **ALB health check targets `/ready`, not `/db/ready`.** This is intentional, and consistent with the Gate 01 finding: a database outage would fail every task's `/db/ready` at once, and ECS would cycle healthy app tasks without fixing the database.
- **Execution role vs task role.** The execution role pulls from ECR, writes logs and reads only this one secret (`secretsmanager:GetSecretValue` scoped to the secret ARN). The task role has no policies, because the application makes no AWS API calls. The password reached the container as an environment variable without appearing in CloudFormation parameters, the template, or any local file. Compare Gate 01's `.env`.
- **TLS to the database.** The app connects with `sslmode=require`.
- **Lab compromises, as stated in the README:** single NAT (AZ dependency), Single-AZ RDS, no backups or final snapshot, master user used by the app, no secret rotation, HTTP only. Production would use Multi-AZ, `DeletionPolicy: Snapshot`, backup retention ≥ 7 days, `DeletionProtection: true`, a least-privilege app user, rotation, and HTTPS.
- **Version pinning.** The pinned 16.10 had been retired by AWS, which shows the maintenance cost of exact engine pins. Pinning remains the reproducible choice. Checking `describe-orderable-db-instance-options` before deploying turned a mid-deploy rollback into a one-line fix.

## Cleanup

| Field | Value |
|---|---|
| `cleanup_aws.sh` run (UTC) | started 2026-12-06T22:06:44Z (`ACK_PERMANENT_DELETE=yes`, `CONFIRM_ACCOUNT_ID=4615…7802`) |
| Result | `Cleanup complete.` The stack was deleted (CloudFormation waiter returned), then the ownership-tagged ECR repo `seir-m3-lab03-gate02` was deleted. The RDS instance and its synthetic ledger were permanently deleted (no final snapshot, no backups, by design). |
| Leftover sweep (us-east-1) | Stack `seir-m3-lab03-gate02` does not exist. No RDS instances, no NAT gateways, no ALBs, no Elastic IPs, no `10.83.0.0/16` VPC. No `DbSecret*` secret listed (`list-secrets` hides secrets scheduled for deletion). ECR shows only `ecs-agent-classroom` and `seir-cobol-finance`, which predate Lab 03. |
| Approximate stack lifetime / cost | ~21:52Z → ~22:15Z (≈ 25 min), about $0.06 at ≈ $0.15/hr |
