# Project 04 QA layer — executable Gherkin checks for Gate A4

**Student addition, not course material.** The course packages ship unit tests that use mocks plus a happy-path
smoke task. This folder adds the checks a QA engineer would expect before calling a deployment secure: negative
tests against the **deployed** system, written as Gherkin so the feature files double as documentation.

## What is tested

| Feature file | What it proves | How | A4 criteria |
|---|---|---|---|
| `features/static_regressions.feature` | Offline regression checks for every defect that reached a deployment or live test: A-record `ServiceRegistries` without ContainerPort, valid OPA log level, audit logging configured in every B3 entrypoint, audit on / httpx off after the MCP SDK loads, `nbf` optional, copied modules identical, no internet-wide ingress, private encrypted RDS, cfn-lint clean | Reads files; imports gate code in a subprocess | Regressions A1-F6, B2-F1/F2, B3-F1..F4, A4-F3 |
| `features/a4_network_boundaries.feature` | Every security group allows only its intended caller; the gateway has no route to RDS; no public IPs, internet gateway routes or new load balancers | EC2, ECS and ELB describe APIs | 2, 3, 4 |
| `features/a4_iam_least_privilege.feature` | Each execution role reads only its own task's secrets; application task roles have no AWS permissions | IAM policy simulation (no secrets read) | 5 |
| `features/a4_task_definitions.feature` | The running gateway task has no DB credential; the bank task has only the reader credential; images pinned by digest; ECR immutable and scanned | ECS and ECR describe APIs | 1, 5 |
| `features/a4_in_vpc_reachability.feature` | Real connection attempts from three network positions: the gateway's SG, the smoke client's SG and another VPC workload's SG | One-off Fargate tasks running `probe.py` | 2, 3, 6, 7 |
| `features/a4_audit_trail.feature` | Both services emit strict audit events to CloudWatch, gateway calls correlate to bank events, and no secrets or request details appear in logs | CloudWatch Logs, Secrets Manager (values compared, never printed) | 8 |
| `features/c3_durable_lifecycle.feature` | C3 LangGraph lifecycle across process restarts (pause, resume, terminal and duplicate guards) via the CLI; `known_gap` graph probes show a paused case can be closed unreviewed by restarting it, LOW-declared denials skip review, failures never reach `FAILED`, thread binding unchecked | Local: CLI subprocesses + `c3_harness.py`, temp SQLite | C3 1–7 |
| `features/d3_adversarial_evidence.feature` | D3 out-of-scope read traced across six signed sources; live-evidence checker fails offline, edited, incomplete, quarantined and over-claiming collections; `known_gap` scenarios show relabelled offline evidence passes and a deny-everything policy is not detected | Offline, `d3_harness.py` subprocess | D3 |
| `features/d2_signed_collection.feature` | D2 Ed25519 source envelopes: six signed layers verify; corruption, cross-source keys, unknown keys, wrong log group, unsigned B3 lines and self-attestation are quarantined as digests; `known_gap` scenarios show replay across runs, forgeable unsigned collector output and receipts without signatures | Offline, `d2_harness.py` subprocess, in-memory keys | D2 checklist |
| `features/d1_evidence_chain.feature` | D1 hash-chained manifest: builds and verifies, detects six kinds of edits, rejects foreign and malformed input; `known_gap` scenarios show full rewrite and truncation still verify, redaction misses bare JWTs and AWS keys, producers self-declare verification | Offline, `d1_harness.py` subprocess | D1 DoD |
| `features/c4_cloud_lifecycle.feature` | C4 lifecycle as separate ECS tasks on the separate checkpoint RDS: concurrent starts, state across task replacement, reject/terminal/duplicate guards, runtime credential and network isolation; `known_gap` graph restart with the runtime credential closes a paused case unreviewed | One-off C4 IncidentTask runs (~10 tasks) | C4 DoD |
| `features/c2_specialist_contracts.feature` | C2 Pydantic contracts reject hostile events and reports (privilege fields, forged evidence, executed actions, tampering); `known_gap` scenarios characterize client-controlled severity and self-asserted provenance | Offline, imports the C2 package | C2 DoD |
| `features/b2_live_identity.feature` | The B2 proxy with **real Cognito tokens**: entitled reads, account-scope denials, contract rejections, wrong audience, tampered and unsigned tokens, an MCP SDK client flow, and fail-closed on OPA outage | Local B2 stack + `identity/` Cognito stack | B2 1–4, 7 |

Each in-VPC scenario includes a **positive control**, a connection that must succeed, so a "blocked" result
cannot be explained by broken DNS or networking. `probe.py` was also checked locally with a deliberately wrong
expectation to confirm it fails (exit 1) when it should.

## Layout

```text
qa/
  features/*.feature        Gherkin scenarios (the documentation)
  test_a4_*.py              pytest-bdd step definitions, one per feature
  conftest.py               account guard, stack fixtures, shared Background step
  a4lib.py                  helpers: SG rule flattening, IAM simulation, probe launcher
  probe.py                  runs inside the probe task; stdlib + httpx + mcp only
```

## Running

Requires the A4 stack (`seir-m3-project04-a4`) and Lab 03 Gate 02 stack (`seir-m3-lab03-gate02`) deployed, with
AWS credentials for that account. Tests skip if a stack is missing.

```bash
python -m pip install -r requirements.txt
cd module3/project04/qa
export CONFIRM_ACCOUNT_ID=<12-digit account>   # refuses to run against any other account

python -m pytest -m "aws and not invpc" -v      # read-only API checks, free
python -m pytest -m invpc -v -s                 # launches 3 Fargate probe tasks (~1 Fargate minute each)
```

Run the audit trail feature after `scripts/verify.sh` or the in-VPC probes, so there is recent traffic to inspect.

The B2 identity feature needs the Cognito stack (`../identity`) and a local B2 stack (OPA container
`seir-b2-opa`, A4 MCP on 127.0.0.1:8001, B2 proxy on 127.0.0.1:8000; see `project04_gate_b2/B2_REPORT.md`):

```bash
python -m pytest -m local -v                    # real Cognito tokens against the local proxy; stops/starts OPA once
```

## Continuous integration

`.github/workflows/project04-qa.yml` runs on every push that touches Project 04, with no AWS credentials:

| Job | What it runs |
|---|---|
| `gate-unit-tests` | Each gate's own test suite (A2–D4, 13 jobs), regenerating the D3 report D4 needs |
| `qa-features` | `pytest -m "static or gate_c2 or gate_c3 or gate_d1 or gate_d2 or gate_d3"` (103 scenarios) |
| `opa-policy` | `opa test` for B2, B3 and B4 policies in the pinned `openpolicyagent/opa:1.10.1` image |
| `shell-syntax` | `bash -n` on every gate, ops and Lab 03 script |

Run the same checks locally with `bash qa/run_local.sh` (set `PYTHON` to your venv's interpreter). Cloud features
(`-m "aws or invpc"`, `-m local` for the B2 identity feature) stay manual because they need deployed stacks.

## Design notes

- **Read-only, except the probes.** The probes start tasks from the existing `SmokeTask` definition, which has
  no secrets, and only override its command and security group.
- **Secrets never leave memory.** The audit feature fetches A4 secret values only to count matches in log lines.
  Assertions report counts, not values.
- **Expected values live in the feature files.** To change an allowed path, change the Gherkin first.
- **Known gaps:** no TLS checks (A4 is plaintext by design; B3 adds TLS), no per-account authorization checks
  (Gate B), and the legacy Lab 03 public ALB is out of scope.
