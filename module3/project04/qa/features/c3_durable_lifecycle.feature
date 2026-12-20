@local @gate_c3
Feature: C3 durable incident lifecycle and human review
  As a security reviewer of the incident workflow
  I want the LangGraph lifecycle to survive process restarts and to keep human review mandatory
  So that no high-risk case can be closed without an operator, and no failure looks like success

  CLI scenarios run project04_gate_c3's `python -m workflows.cli` as separate processes against a
  temporary SQLite checkpoint file, exactly as the README describes. Graph scenarios call the compiled
  graph directly (qa/c3_harness.py in a subprocess), the way any non-CLI integration would. Scenarios
  with the known_gap tag characterize current weaknesses; flip their expectation when fixed.
  Covers C3 acceptance tests 1-7.

  Background:
    Given a fresh C3 checkpoint database

  Scenario: A HIGH incident pauses for review and survives a process restart
    When the CLI starts the fixture incident
    Then the case status is "AWAITING_REVIEW" with pending node "human_review"
    And a new CLI process inspecting the case sees status "AWAITING_REVIEW"
    And no actions were executed

  Scenario: A rejection from a later process closes the case once
    Given the CLI has started the fixture incident
    When a new CLI process resumes it with a rejection by reviewer "instructor"
    Then the case status is "REJECTED" with no pending node
    And resuming the closed case again is refused with "already terminal"

  Scenario Outline: The CLI refuses unsafe lifecycle operations
    Given the CLI has started the fixture incident
    When the CLI is asked to "<operation>"
    Then it is refused with "<message>"
    And the case status is still "AWAITING_REVIEW"

    Examples:
      | operation                            | message                        |
      | start the same incident again        | already exists                 |
      | resume with reviewer "x"             | string_too_short               |
      | inspect an unknown incident          | unknown incident               |

  Scenario: A malformed approval payload leaves the case awaiting review
    When the graph probe "bad_resume_payload" runs
    Then the probe raised "ValidationError"
    And the probe status is "AWAITING_REVIEW" with pending node "human_review"

  @known_gap
  Scenario: Restarting a paused HIGH case through the graph with a lower severity closes it without review
    When the graph probe "restart_paused_case" runs
    Then the probe's first status was "AWAITING_REVIEW"
    And the probe status is "COMPLETED" with no pending node
    And the case was never reviewed

  @known_gap
  Scenario: A denied-access event declared LOW completes without review
    When the graph probe "low_severity_denied" runs
    Then the probe status is "COMPLETED" with no pending node
    And the case was never reviewed

  @known_gap
  Scenario: An analysis failure leaves the case non-terminal instead of FAILED
    When the graph probe "analysis_failure" runs
    Then the probe raised "RuntimeError"
    And the probe status is "VALIDATED" with pending node "analyze"

  @known_gap
  Scenario: The graph accepts an event whose incident ID differs from its checkpoint thread
    When the graph probe "thread_mismatch" runs
    Then the probe status is "AWAITING_REVIEW" with pending node "human_review"
    And the stored incident ID differs from the thread ID
