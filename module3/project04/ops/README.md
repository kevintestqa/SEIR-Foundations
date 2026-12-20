# Project 04 ops — spin the cloud environment up and down

**Student addition.** Wraps the course scripts so the full environment can be rebuilt after a teardown
without remembering the order, flags or leftovers. No course script is modified.

| Script | What it does |
|---|---|
| `up.sh [lab03\|a4\|identity\|b3]` | Brings up everything the target needs, in order: Lab 03 (deploy, migrate, seed 3 transfers) → A4 (deploy, provision, verify) → Cognito identity → B3 (TLS secret, deploy, negative smoke) → QA probe task definition. Skips any stack that already exists. Default `b3`. |
| `down.sh [b3\|a4\|all\|identity]` | Tears down in reverse order. Also removes what the B3 cleanup keeps on purpose (B3 ECR repos and the TLS secret) so `up.sh` can run again. `all` keeps the Cognito stack (idle cost ~0); `identity` removes it too. Requires `ACK_DOWN=yes`. |
| `status.sh` | Read-only: which Project 04 stacks exist and how many hourly-billed resources (NAT, RDS, ALB) are running. |

```bash
export CONFIRM_ACCOUNT_ID=<12-digit account>
bash ops/up.sh            # everything for B3, ~35-40 min from nothing
bash ops/status.sh
ACK_DOWN=yes bash ops/down.sh   # B3 + A4 + Lab 03, ~15 min
```

Timing from nothing: Lab 03 ~15 min (RDS), A4 ~8 min, B3 ~10 min. Lab 03 is the expensive part
(~$0.15/hr: NAT, ALB, RDS), so tear down between sessions.

## Notes

- `up.sh` stops after B3's negative smoke test. B3's positive tests (`qa`, `pytest -m invpc`) and the
  deliberate A4 retirement (`project04_gate_b3/scripts/retire_legacy_a4.sh`) stay manual steps, as the
  course intends.
- Lab 03's ALB allowlist uses your current public IP; rerun Lab 03 if your IP changes.
- A partially failed `up.sh` can leave empty ECR repositories that the course deploy scripts refuse to
  reuse (A4-F2). Inspect them, delete if empty, and rerun.
