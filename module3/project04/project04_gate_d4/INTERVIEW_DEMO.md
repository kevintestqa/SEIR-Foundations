# Five-minute interview demonstration (no unsupported claims)

**0:00–0:45 — Problem:** COBOL synthetic ledger; agents must investigate without gaining transaction authority.

**0:45–1:30 — Architecture:** ECS private B3 JWT+OPA proxy; MCP authorized read; Pydantic contracts; LangGraph incident state; CrewAI specialist functions; independent workflow PostgreSQL vs bank ledger. Identity provider: Amazon Cognito M2M (chosen in B1 against the claims the verifier actually checks).

**1:30–2:30 — Lab demonstration:** Run the D3 synthetic unauthorized-account fixture; show modelled deny 403. Then show the **live** B3 probe results (`external_evidence/d4-02-account-scope-b3.json`): real Cognito token, account 1001 → 200, account 9999 → 403, no bank call. Be clear which parts were live (A4, B2, B3, C4) and which are offline (D1–D3).

**2:30–3:20 — Verification:** Show seven correlated signed fixture records, source-bound public-key trust registry, SHA-256 chain, and a deliberate tamper test. State that ephemeral keys do not attest real AWS sources, and show the known gaps: an unkeyed chain can be rebuilt and the live checker passes relabelled offline evidence (D1-F1, D3-F1).

**3:20–4:15 — Durability:** Show the C4 three-task start/inspect/resume run (`external_evidence/d4-06-durable-response-c4.json`): same thread across separate ECS tasks, rejection recorded once. Then the most important finding: a task holding the runtime credential closed a paused HIGH case without review (C4-F1).

**4:15–5:00 — Assessment:** Show the eight objective-to-evidence mappings and the `EXTERNAL_REVIEW_REQUIRED` verdict with seven live artifacts and one control (D4-05) still without live evidence. Close with the QA layer: Gherkin features that caught issues the course's own tests missed (audit events dropped, httpx URL leak, review bypass).

Likely interviewer question: **What happens if OPA is down?** Policy must fail closed. Observed: with the OPA container stopped the proxy returned 503 and recovered to 200 after restart (B2).

Likely interviewer question: **Does Ed25519 prove AWS authenticity?** No; it proves control of a trusted source-bound private key. Provenance requires secure enrollment and source key protection, separate audit trail and independent digest anchoring.

Likely interviewer question: **What did testing find that the provided tests missed?** Audit logging silently disabled in production entrypoints (A3-F1, B3-F3); the MCP SDK raising the root logger to INFO and leaking internal URLs (B3-F4); a deploy-breaking OPA flag and template defect (B3-F1/F2); human review bypass through the workflow graph (C3-F1/C4-F1).
