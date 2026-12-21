@local @gate_d3
Feature: D3 controlled adversarial scenario and live-evidence acceptance checker
  As an incident investigator
  I want an out-of-scope account read traced across all six sources, and a checker that refuses
  incomplete, offline or altered evidence
  So that only genuine, complete, authenticated live evidence can pass D3 acceptance

  Runs the D3 package offline (qa/d3_harness.py in a subprocess, cwd = the D3 gate). The scenario
  is an agent entitled to account 1001 reading account 9999. The checker is
  adversarial.acceptance.assess, used by scripts/check_live_evidence.py. Scenarios with the
  known_gap tag show what the checker cannot detect on its own.

  Scenario: The offline scenario traces the denied read across six source types
    When the offline D3 scenario runs
    Then its phases are "TOKEN_ACCEPTED, POLICY_DENIED, MCP_BLOCKED, ANALYSIS_RECORDED, REVIEW_PENDING, TASK_OBSERVED, REVIEW_REJECTED"
    And 7 events from 6 source types are signature-verified in a verified manifest
    And it reports a simulated 403, executes no actions and claims no live testing

  Scenario: The scenario refuses to model an authorized read
    When the scenario is asked to read the authorized account 1001
    Then the request is refused

  Scenario Outline: The live checker fails incomplete, offline or altered evidence
    When the live checker assesses "<collection>"
    Then the assessment fails with a reason containing "<reason>"

    Examples:
      | collection                                    | reason                        |
      | the offline fixture collection                | not collected from live       |
      | a manifest event edited without rebuilding    | manifest integrity invalid    |
      | the OPA denial removed and the chain rebuilt  | missing OPA denial            |
      | one receipt removed                           | missing source-verification   |
      | a nonempty quarantine                         | nonempty quarantine           |
      | a claim that cloud origin is proven           | must not claim cloud origin   |

  @known_gap
  Scenario: Offline evidence relabelled as CloudWatch collection passes the live checker
    When offline evidence is relabelled as live with "nothing else changed"
    Then the live checker passes it

  @known_gap
  Scenario: A denial of the authorized account passes, so a deny-everything policy is not detected
    When offline evidence is relabelled as live with "the denied account changed to the authorized account 1001"
    Then the live checker passes it
