@aws @invpc
Feature: A4 reachability from inside the VPC
  As a security reviewer
  I want to attempt real connections from different network positions
  So that security group rules are proven by behavior, not only by configuration

  Each scenario launches one short-lived Fargate task from the SmokeTask image
  (no secrets injected) into the given security group. The task runs probe.py,
  which prints one JSON result per row and exits non-zero on any mismatch.

  Expectations:
    open    = TCP handshake completed
    blocked = connection timed out (security groups drop silently)
    error   = the MCP server returned a tool error

  Every scenario includes a positive control (a connection that must succeed),
  so "blocked" cannot be explained by broken DNS or networking.
  Cost: about one Fargate minute per scenario. Covers A4 criteria 2, 3, 6 and 7.

  Background:
    Given the A4 stack and the Lab 03 base stack are deployed

  Scenario: A workload in the gateway's position cannot reach the database
    Given a probe task placed in the "McpSG" security group
    When it attempts the connections
      | check | target                             | expect  |
      | http  | bank-read /internal/v1/accounts/1001 | 403   |
      | tcp   | database:5432                      | blocked |
    Then every probe result matches its expectation

  Scenario: The smoke client reaches only the MCP gateway, and only its two read tools
    Given a probe task placed in the "SmokeSG" security group
    When it attempts the connections
      | check     | target                                   | expect                                          |
      | tcp       | mcp:8000                                 | open                                            |
      | tcp       | bank-read:8765                           | blocked                                         |
      | tcp       | database:5432                            | blocked                                         |
      | mcp_tools | mcp                                      | get_account_summary,get_transaction_history     |
      | mcp_call  | get_account_summary account_id=1001      | ok                                              |
      | mcp_call  | get_account_summary account_id=-5        | error                                           |
      | mcp_call  | get_transaction_history account_id=1001 limit=51 | error                                   |
      | mcp_call  | transfer_funds from_account=1001 to_account=1002 | error                                   |
    Then every probe result matches its expectation

  Scenario: Other workloads in the VPC cannot reach the gateway or the bank adapter
    Given a probe task placed in the "Lab03TaskSG" security group
    When it attempts the connections
      | check | target         | expect  |
      | tcp   | database:5432  | open    |
      | tcp   | mcp:8000       | blocked |
      | tcp   | bank-read:8765 | blocked |
    Then every probe result matches its expectation
