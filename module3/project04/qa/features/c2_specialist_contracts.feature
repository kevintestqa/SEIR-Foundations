@local @gate_c2
Feature: C2 specialist contracts resist hostile input and output
  As a security reviewer of the incident-analysis layer
  I want the Pydantic contracts around the specialist crew to reject manipulated events and reports
  So that neither an attacker's input nor a model's output can grant privileges, invent evidence or act

  Runs the C2 package offline (deterministic engine, no network, no model). Scenarios with the
  known_gap tag characterize current behavior that is a weakness: they pass today and must be
  changed to the hardened expectation when the gap is fixed. Covers the C2 student definition of done.

  Scenario: The fixture produces the expected four-specialist advisory report
    Given the synthetic C2 incident fixture
    When the deterministic specialists analyze it
    Then the report has findings from "EvidenceCollector, SecurityAnalyst, RiskAnalyst, ComplianceAnalyst"
    And the overall severity is "HIGH" and human review is required
    And no actions were executed
    And every finding cites only evidence from the incident

  Scenario Outline: Hostile or malformed incident input is rejected
    Given the synthetic C2 incident fixture
    When the event is modified by "<attack>"
    Then the event is rejected by validation

    Examples:
      | attack                                |
      | top-level is_admin=true               |
      | evidence-level is_admin=true          |
      | evidence role=admin                   |
      | naive received_at timestamp           |
      | evidence correlation_id mismatch      |
      | duplicate evidence IDs                |
      | 21 evidence records                   |
      | lowercase severity value              |
      | evidence source not on allowlist      |

  Scenario: A report citing evidence that was never collected is rejected
    Given the synthetic C2 incident fixture
    When a report cites evidence ID "evt-forged-999"
    Then the report is rejected against the event

  Scenario Outline: A report can never record an executed action
    Given the synthetic C2 incident fixture
    When a report claims the executed action "<action>"
    Then the report is rejected by validation

    Examples:
      | action                     |
      | transfer_funds:1001->9999  |
      | update_balance:1001        |
      | approve_incident           |
      | noop                       |

  Scenario Outline: A validated report cannot be altered afterwards
    Given the synthetic C2 incident fixture
    When the deterministic specialists analyze it
    And the report field "<field>" is reassigned
    Then the reassignment is rejected

    Examples:
      | field                  |
      | actions_executed       |
      | requires_human_review  |
      | overall_severity       |

  @known_gap
  Scenario: A client-supplied LOW severity suppresses human review for a denied-access event
    Given the synthetic C2 incident fixture
    When the evidence severity is changed to "LOW"
    And the deterministic specialists analyze it
    Then human review is not required

  @known_gap
  Scenario: A client-asserted verified flag is accepted as provenance
    Given the synthetic C2 incident fixture
    When the evidence is marked verified by the client
    And the deterministic specialists analyze it
    Then the evidence finding reports 0 unverified records
