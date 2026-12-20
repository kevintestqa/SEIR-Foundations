# Project 04 Gate C2 Report — CrewAI specialists and Pydantic incident contracts

| Field | Value |
|---|---|
| Student | Kevin Willocks |
| Date (UTC) | 2026-12-20 |
| Scope | Local only, deterministic engine. No network, no model, no AWS. |
| Repository baseline | `project04` branch at `de4754f` (C1 review) |
| Data | Synthetic fixture `fixtures/incident.json` (`verified: false`) |
| Result | All student definition-of-done items met; two contract weaknesses characterized (C2-F1, C2-F2) |

## Environment

| Component | Version / note |
|---|---|
| Host | macOS 27.3 on Apple Silicon (`arm64`) |
| Python | 3.12.15, `~/.venvs/seir-p04`; `pydantic` 2.14.4, `pytest` 9.2.0, `pytest-bdd` 9.0.1 |
| CrewAI | Not installed. The optional live path (`requirements-live.txt`, `C2_ALLOW_LIVE_CREW=I_ACCEPT_MODEL_COSTS`) was not run: it incurs model charges and is not required for the definition of done. |

## Results

| Suite | Result |
|---|---|
| `python -m pytest -v` (course) | **19 passed** |
| `python demo.py --mode deterministic` | Matches the README's expected output (below) |
| `qa/features/c2_specialist_contracts.feature` (student, `pytest-bdd`) | **20 passed**, including 2 `known_gap` characterizations |

Demo output (deterministic, excerpt):

```text
engine: deterministic | severity: HIGH | human review: True | actions_executed: []
  EvidenceCollector  MEDIUM  Evidence provenance review         evidence=['evt-001'] controls=[]
  SecurityAnalyst    HIGH    Security event: mcp_tool_denied    evidence=['evt-001'] controls=['NIST-CSF-PR.AA']
  RiskAnalyst        HIGH    Incident severity assessment       evidence=['evt-001'] controls=[]
  ComplianceAnalyst  LOW     Educational control mapping        evidence=['evt-001'] controls=['NIST-CSF-PR.AA']
recommendations: preserve correlation-linked evidence and verify provenance; escalate for human review before any remediation
```

## Student definition of done

| Item | Result | Evidence |
|---|---|---|
| Tests complete with zero failures | ✅ | 19/19 course tests; 20/20 QA scenarios |
| Four specialist categories in report | ✅ | EvidenceCollector, SecurityAnalyst, RiskAnalyst, ComplianceAnalyst (demo; QA scenario 1) |
| Input adding `is_admin=true` rejected | ✅ | Rejected at top level and inside evidence; `role=admin` also rejected (`extra="forbid"`) |
| Forged evidence ID in report rejected | ✅ | A schema-valid report citing `evt-forged-999` fails `validate_report_against_event` ("finding references unknown evidence") |
| `actions_executed` cannot contain money transfer or other actions | ✅ | `max_length=0`: `transfer_funds:1001->9999`, `update_balance:1001`, `approve_incident` and even `noop` rejected; reassigning the field after validation also rejected (`validate_assignment=True`) |
| Explain verified vs. unverified provenance | ✅ | Below |
| Deliver JSON output and explain who owns durable state | ✅ | Demo output above; below |

Additional hostile inputs rejected (QA): naive timestamp, evidence correlation mismatch, duplicate evidence IDs, 21 evidence records (max 20), lowercase severity, source not on the allowlist (`attacker_api`). A validated report's `requires_human_review` and `overall_severity` cannot be reassigned either.

### Verified vs. unverified provenance

`verified` is a field **inside the event**, so it is only a claim by whoever sent the event. Verification means the platform itself established where a record came from: an authenticated emitter (Gate B identity), a signed envelope checked against a pinned key (Gate D2), or a record the investigator collected directly through the protected MCP path. Until then, every record is treated as unverified. C2 handles this correctly only when the client tells the truth: a client that sets `verified: true` is believed (C2-F2).

### Who owns durable state

Not C2. C2's `run_specialists()` is a pure function: validated `IncidentEvent` in, validated `SpecialistReport` out, with no database, checkpoint or status field it can write. In Gate C, **LangGraph** owns the incident lifecycle (C3: SQLite checkpoints locally; C4: a separate PostgreSQL instance with its own `workflow_app` role). The **banking ledger** stays authoritative for money and is never reachable from the specialist layer.

## Findings

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| C2-F1 | Medium | **A client-supplied severity controls human review.** A `mcp_tool_denied` event sent with `severity: LOW` yields `requires_human_review: false`. The deterministic rules trust the event's severity and have no floor per event type. Characterized by a `known_gap` scenario. | LangGraph (C3) should require review for security event types such as `mcp_tool_denied` and `token_rejected` regardless of declared severity, or derive severity from verified evidence |
| C2-F2 | Medium | **A client-asserted `verified: true` is accepted.** The EvidenceCollector then reports "0 are not independently verified" and lowers its finding to LOW. Characterized by a `known_gap` scenario. | Ignore or strip `verified` from untrusted input; only the platform should set it (Gate D2 signed envelopes) |
| C2-F3 | Medium | **The live model can omit evidence and lower severity.** `SpecialistReport` checks that `overall_severity` matches the findings present, not that every high-severity evidence record produced a finding; a model that leaves out the HIGH finding returns a consistent LOW report without human review | Floor: `validate_report_against_event` should require overall severity ≥ the highest input evidence severity |
| C2-F4 | Low | `Evidence.event_type` is an unconstrained string (3–100 characters) and is passed into the live model prompt, an injection channel; the adapter correctly omits `summary` and `description` | Make `event_type` an enum of known event types |
| C2-F5 | Info | The live CrewAI path is untested here (no model, by choice) and the README says it was never integration-tested; `max_iter`/`max_rpm` are not a hard cost or time budget | C3/C4 must enforce external timeouts and budgets before any live use |

## Declarations

- [x] Synthetic data only; no network calls, no model calls, no AWS.
- [x] No course files modified in this gate; student additions are in `module3/project04/qa/`.
- [x] Offline success is not presented as proof of any deployed boundary.
