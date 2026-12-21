# Project 04 Gate D2 Report — Authenticated source collection and evidence provenance

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-21 |
| Scope | Local only. In-memory Ed25519 keys; no live emitters or CloudWatch collection (no service emits signed envelopes yet). |
| Repository baseline | `project04` branch at `b9efcc9` |
| Result | All locally testable checklist items met; live-emitter items recorded as **pending**; three post-signing provenance gaps characterized (D2-F1 to D2-F3) |

## Results

| Suite | Result |
|---|---|
| `python -m pytest -q` (course, incl. D1 regression) | **46 passed** (the checklist's expected count) |
| `scripts/build_synthetic_evidence.py` | 1 manifest, 6 receipts, 0 quarantined; claims `cloud_origin_proven: false`, `complete_log_delivery_proven: false`, `deployed_issuer_or_service_identity_proven: false` |
| README tamper demo (`make_demo.py` + `collectors.cli`) | Untampered JWT envelope: exit 0, 1 signed event. Summary edited after signing: **exit 2**, 1 quarantine entry (digest, `reason: ValueError`), 0 receipts. Demo directory contains public keys and signed events only (0 private keys). |
| `qa/features/d2_signed_collection.feature` (student, `pytest-bdd`) | **13 passed**, including 3 `known_gap` characterizations |

## What D2 fixes from D1

| D1 gap | D2 control | Tested |
|---|---|---|
| D1-F4 producers self-declare verification | `source_verified` is rejected if set by the producer; the collector sets it only after an Ed25519 signature verifies against a key pinned to that source | ✅ pre-marked events quarantined |
| No source authentication (D1 control 1) | One key per source; key ID bound to exactly one source; envelope source, event source and configured log group must all agree | ✅ cross-source key use, source mismatch, wrong log group quarantined |
| Raw untrusted bodies in evidence | Quarantine keeps only a SHA-256 of the line, never its body | ✅ no quarantine entry stores the raw record |

## Checklist (README)

| Item | Result | Evidence |
|---|---|---|
| 46 Python tests pass locally, including D1 regression | ✅ | 46/46 |
| Explain why IAM-signed CloudWatch reads do not authenticate log messages | ✅ | Below |
| Corruption, unknown keys, source spoofing, duplicate IDs and unsigned B3 logs never become source-verified | ✅ | QA: 8 quarantine cases (summary edited after signing, JWT key signing an OPA event, envelope/event source mismatch, unknown key ID, wrong log group, garbage signature, real B3 proxy audit line format, pre-marked `source_verified`) plus duplicate-in-run |
| Independently managed public-key enrollment and one real signed emitter | ⏳ Pending | No B3/C4 service emits signed envelopes; adding emitter adapters is out of scope for this gate |
| Collector IAM read-only scope and CloudWatch allowlist | ⏳ Pending | `collectors/cloudwatch.py` covered by unit tests with mocks only; no live run |
| Real logs from an end-to-end IdP/MCP/OPA incident | ⏳ Pending | Live B2/B3 runs exist (B3_REPORT), but their logs are unsigned and would be quarantined, as the README requires |
| D1 digests, receipt counts, completeness and retention | ⚠️ | Digests and receipt counts confirmed; completeness explicitly not proven (`complete_log_delivery_proven: false`); retention not addressed |
| Unverified runtime dependencies recorded as pending | ✅ | This table |

### Why an IAM-signed CloudWatch read does not authenticate a log message

The SigV4 signature on `logs:FilterLogEvents` proves **the collector** is an authorized AWS principal and that it talked to CloudWatch. It says nothing about who wrote each message: any principal with `logs:PutLogEvents` on that group (a compromised task, a misconfigured role, an operator) can write a line that looks like an OPA decision. CloudWatch also does not prove completeness: messages can be missing, delayed or filtered out of the queried window. Origin of a message is only established by something the writer alone can produce, here an Ed25519 signature from a key held by that service and pinned in the collector's registry.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| D2-F1 | High (for audit use) | **The collector's output is unsigned.** Taking an authenticated collection, flipping the OPA event from `deny` to `allow` and rebuilding the D1 chain yields a manifest that verifies and still declares `all_sources_verified: true`. Source signing moved trust from producers to whoever holds the collector output. | Sign the manifest and receipts with a collector key, and anchor the final digest externally (write-once storage or a timestamping authority) |
| D2-F2 | Medium | **Receipts claim `signature_verified: true` without carrying the signature** (fields: event ID, key ID, payload digest, locator, flags); the manifest event is also redacted after verification. A third party cannot re-verify origin from the stored evidence. | Store the original signed envelope (or the signature plus the exact signed payload) alongside the receipt |
| D2-F3 | Medium | **Replay across runs.** Duplicate detection is per collection; the same signed event is accepted as verified again in a later run | Persist seen event IDs (or receipt digests) across collections and bind events to a collection window |
| D2-F4 | Low | Redaction runs after verification, so D1-F3's gaps (bare JWTs, AWS key IDs) still apply to verified summaries | Reject credential-shaped content at the emitter |
| D2-F5 | Info | No deployed service emits signed envelopes; existing B3/C4 logs are correctly quarantined, so live collection today would yield zero verified events | Emitter adapters per service (README "Connecting a real ECS service") |

## Declarations

- [x] Synthetic data only; keys generated in memory for each test run; no private keys written to disk.
- [x] No AWS calls; live CloudWatch collection and real emitters recorded as pending, not passed.
- [x] No course files modified; student additions are in `module3/project04/qa/` (`d2_harness.py`, feature, steps).
