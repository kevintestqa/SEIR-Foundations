# Project 04 Gate D4 Report — Final capstone assessment

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-21 |
| Scope | Local capstone build plus sanitized artifacts from the live A4/B2/B3/C4 runs. No AWS calls in this gate. |
| Repository baseline | `project04` branch at `05a7bbd` |
| Verdict | **`EXTERNAL_REVIEW_REQUIRED`** (7 live artifacts, 1 control without live evidence); synthetic-only build correctly reports `SYNTHETIC_ONLY_NOT_LIVE_VERIFIED` |

## Results

| Check | Result |
|---|---|
| `python -m pytest -q` | **71 passed** after regenerating `evidence_output/d3-offline-report.json` (D4-F1) |
| `python -m capstone` (synthetic only) | `verdict=SYNTHETIC_ONLY_NOT_LIVE_VERIFIED; offline_chain_valid=True; mapped_controls=8`; all 8 controls `LIVE_EVIDENCE_MISSING`, `compliance_assertion: false` |
| `python -m capstone --external-artifact-index external_evidence/index.json` | `verdict=EXTERNAL_REVIEW_REQUIRED`; D4-01..04, 06..08 `EXTERNAL_REVIEW_REQUIRED` (1 artifact each, SHA-256 recomputed by the tool); D4-05 `LIVE_EVIDENCE_MISSING` |
| Artifact path traversal (`../README.md`) | Refused: `artifact path must remain inside evidence directory` |
| Artifact sanitization scan | No account ID, public IP, JWT fragments, private keys or client secrets |

## Deliverables (README "Submission")

| Item | Status |
|---|---|
| `d4-assessment.json` | Generated locally as `evidence_output/d4-with-artifacts.json` (git-ignored; reproducible with the command above) |
| Relevant D3 manifest | `evidence_output/d3-offline-report.json` (regenerated, git-ignored); D3_REPORT records its timeline |
| Test output | This report and every gate report A1–D4 |
| Sanitized logs if live | `external_evidence/` (7 JSON artifacts + `index.json`), extracted from the B2/B3/C4 runs |
| Architecture diagram | `architecture.md` (course) and the trust-boundary diagram in `project04_gate_c1/C1_REVIEW.md` |
| `CAPSTONE_REPORT.md` completed | ✅ |
| `LIVE_ACCEPTANCE.md` evidence checklist | ✅ 8 OBSERVED (2 partial), 1 PENDING, 1 FAILED, 2 BLOCKER |
| 5-minute demo with no credentials | `INTERVIEW_DEMO.md` updated with observed results |
| Written list of unverifiable claims | Below |

## Unverifiable or unverified claims

1. That any log record was written by the service it names (no signed emitters; D2-F5).
2. That collected evidence is complete or unaltered after collection (no external anchor; collector output unsigned).
3. That a human reviewer's identity is who the record says (asserted label).
4. That the AI specialists analyzed real gateway evidence (fixtures only; C1-F1).
5. That a live end-to-end six-source trace exists (correlation breaks at the proxy; B3-F5).
6. Production readiness of any component; mappings to NIST/CIS/OWASP are illustrative.

## Project findings register (highest severity per theme)

| Theme | Finding | Gate | Status |
|---|---|---|---|
| Human review | Paused HIGH case closed without review by restarting through the graph; reproduced in AWS | C3-F1, C4-F1 | Open |
| Human review | Client-declared severity and `verified` flag suppress review / fake provenance | C2-F1, C2-F2, C3-F2 | Open |
| Evidence provenance | Unkeyed chain rebuildable; truncation undetected; collector output unsigned; live checker passes relabelled offline evidence | D1-F1/F2, D2-F1, D3-F1 | Open |
| Correlation | Proxy correlation ID never reaches gateway backend or bank (0/3) | B3-F5 | Open |
| Audit logging | Audit events silently dropped without logging config; MCP SDK raises root logger to INFO and leaked internal URLs with account numbers | A3-F1, B3-F3, B3-F4 | Fixed (B3/B4), verified live |
| Deployability | Course defects that broke deployment: ContainerPort on A-record registries (A4, B3), OPA `--log-level=warn`, provision bind parameter, missing `nbf` support for Cognito | A1-F6, B3-F1, B3-F2, A4-F1, B2-F1 | Fixed (upstream #40/#41 or student change) |
| Identity design | Gateway→bank shared static token; Cognito audience bound to client ID | B1-F2, B1-F1 | Accepted for lab |
| Abuse resistance | No rate limiting or replay control in any gate | B1-F4 | Open |

## Findings (this gate)

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| D4-F1 | Medium | Upstream PR #38 ("drop … generated files") removed `evidence_output/d3-offline-report.json`, which four D4 tests read; a fresh clone fails 4 of 71 tests, and the README still calls `d4-assessment.json` an included sample | Regenerated locally with D4's own `adversarial.cli`; upstream should generate the fixture in the test or restore it |
| D4-F2 | Low | External artifacts carry a free-text reviewer and `verified_observation: true` that the tool cannot authenticate (as the README states); a student can self-review | Reviewer recorded as "student self-review; instructor review pending" |
| D4-F3 | Info | The template report and register assumed no live deployment; this project's live runs required rewriting most PENDING entries as OBSERVED, partial, FAILED or BLOCKER with references | Completed in `LIVE_ACCEPTANCE.md` |

## Declarations

- [x] Synthetic data only; artifacts sanitized (no account ID, IP, tokens, keys, secrets).
- [x] No compliance or production claim; verdict remains `EXTERNAL_REVIEW_REQUIRED`.
- [x] Course templates `CAPSTONE_REPORT.md`, `LIVE_ACCEPTANCE.md`, `INTERVIEW_DEMO.md` completed as submission deliverables; no D4 code modified.
- [ ] Reviewer approval / date: ______________________
