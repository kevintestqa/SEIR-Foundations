@local @gate_d2
Feature: D2 signed source envelopes and quarantine
  As an incident investigator
  I want each layer's events signed by that layer's own key and verified against pinned public keys
  So that only authenticated events become source-verified evidence and everything else is quarantined

  Runs the D2 collector offline (qa/d2_harness.py in a subprocess, cwd = the D2 gate) with
  per-source Ed25519 keys generated in memory for each run. Covers the D2 instructor checklist items
  that can be tested locally: corruption, unknown keys, source spoofing, duplicate IDs and unsigned
  B3 logs never become source-verified. Scenarios with the known_gap tag characterize limits that
  remain after source signing.

  Scenario: Six correctly signed events become one source-verified manifest
    When each layer's event is signed with its own key and collected
    Then 6 events are signature-verified with nothing quarantined
    And the manifest declares all sources verified
    And the collection does not claim cloud origin or complete log delivery

  Scenario Outline: Invalid or unauthenticated records are quarantined as digests only
    When the collector receives "<record>"
    Then no event is signature-verified and 1 record is quarantined
    And the quarantine entry stores no raw record body

    Examples:
      | record                                      |
      | summary edited after signing                |
      | the JWT key signing an OPA event            |
      | envelope source differing from event source |
      | an unknown key ID                           |
      | a record from the wrong log group           |
      | a garbage signature                         |
      | an unsigned B3 proxy audit line             |
      | an event pre-marked source_verified         |

  Scenario: The same signed event twice in one collection is accepted once
    When one signed event appears twice in a single collection
    Then 1 event is signature-verified and 1 record is quarantined

  @known_gap
  Scenario: A signed event can be replayed in a later collection run
    When one signed event is collected in two separate runs
    Then both runs report it as signature-verified

  @known_gap
  Scenario: The collector's output is unsigned, so a verified manifest can be forged
    When an authenticated collection is edited to turn the OPA denial into "allow" and rebuilt
    Then the forged manifest verifies and still declares all sources verified

  @known_gap
  Scenario: Receipts assert a verified signature without carrying the signature
    When a signed event is collected
    Then its receipt claims the signature was verified
    And the receipt does not contain the signature for independent re-verification
