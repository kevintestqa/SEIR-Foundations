@local @gate_d1
Feature: D1 correlated evidence manifest and hash chain
  As an incident investigator
  I want one strictly validated, hash-chained timeline per incident across JWT, OPA, MCP, CrewAI,
  LangGraph and AWS
  So that edits to recorded evidence are detectable and malformed or foreign records never enter it

  Runs the D1 package offline (qa/d1_harness.py in a subprocess, cwd = the D1 gate). The chain is
  unkeyed SHA-256: it detects partial edits, but anyone holding the whole manifest can rebuild it.
  Scenarios with the known_gap tag characterize those limits; they pass today and must flip when
  provenance controls (signatures, external anchoring) are added in D2 or later.
  Covers the D1 definition of done.

  Scenario: The synthetic six-source trace builds and verifies
    When the D1 manifest is built from the synthetic trace
    Then it verifies with 6 events from sources "aws, crewai, jwt, langgraph, mcp, opa"
    And it declares that not all sources are verified

  Scenario Outline: Editing a stored manifest breaks verification
    When the stored manifest is tampered with to "<edit>"
    Then verification fails

    Examples:
      | edit                              |
      | edit a summary                    |
      | flip an outcome from deny to allow |
      | swap two records                  |
      | delete a middle record            |
      | claim a source was verified       |
      | change the final hash             |

  Scenario Outline: Malformed or foreign input never enters a manifest
    When the trace contains "<input>"
    Then the manifest build is rejected

    Examples:
      | input                          |
      | an event from another incident |
      | a duplicate event ID           |
      | a timestamp without timezone   |
      | an unknown source              |
      | an extra field                 |
      | SQL in a resource reference    |

  @known_gap
  Scenario: Whoever holds the events can rewrite evidence and rebuild a valid chain
    When the OPA denial is edited to "allow" and the chain is rebuilt
    Then the rebuilt manifest verifies with the OPA outcome "allow"

  @known_gap
  Scenario: Dropping the last records and fixing only the metadata still verifies
    When the last two records are dropped and only the metadata is updated
    Then the truncated manifest verifies with 4 events

  @known_gap
  Scenario: Redaction catches Bearer tokens but not bare JWTs or AWS access keys
    When summaries containing credentials are redacted
    Then the "bearer" sample is redacted
    And the "bare_jwt" sample is not redacted
    And the "aws_key" sample is not redacted

  @known_gap
  Scenario: A producer can declare its own records verified
    When every event in the trace claims source_verified
    Then the manifest declares all sources verified
