@aws @invpc @identity
Feature: B3 identity, TLS and isolation from inside the VPC
  As a security reviewer
  I want real Cognito-authenticated clients to exercise the deployed B3 gateway over TLS
  So that the B3 positive and negative requirements are proven in ECS, not only locally

  Each probe scenario launches one Fargate task (qa/infra/b3_probe.yaml: B3 gateway image, Cognito
  client credentials and the B3 lab CA injected by ECS) into the named security group. qa/b3_probe.py
  fetches real tokens, runs each row and prints one JSON result per row; tokens are never printed.
    token kinds: observer (account 1001), other (wrong audience), tampered, alg-none, none
    tls target:  "<trust store> <server name>", where system = public CAs only, lab-ca = B3 classroom CA
  Covers the B3 README's definition of done: positive IdP path, negative tokens, TLS hostname
  validation, proxy-only ingress, no gateway path to RDS, A4 retirement and audit evidence.

  Background:
    Given the A4, B3 and identity stacks are deployed with the B3 probe task

  Scenario: An authorized client completes the MCP flow and policy decisions over TLS
    Given a B3 probe task placed in the "ClientSG" security group
    When it runs the checks
      | check | token    | target                                   | expect |
      | mcp   | observer | -                                        | ok     |
      | call  | observer | get_account_summary account_id=1001      | 200    |
      | call  | observer | get_account_summary account_id=9999      | 403    |
      | call  | observer | transfer_funds account_id=1001           | 400    |
      | call  | other    | get_account_summary account_id=1001      | 401    |
      | call  | tampered | get_account_summary account_id=9999      | 401    |
      | call  | alg-none | get_account_summary account_id=1001      | 401    |
      | call  | none     | get_account_summary account_id=1001      | 401    |
    Then every B3 probe result matches its expectation

  Scenario: The proxy's TLS identity is verified by chain and hostname
    Given a B3 probe task placed in the "ClientSG" security group
    When it runs the checks
      | check | token | target                           | expect   |
      | tls   | -     | lab-ca mcp-auth.seir-b3.internal | ok       |
      | tls   | -     | system mcp-auth.seir-b3.internal | rejected |
      | tls   | -     | lab-ca wrong.seir-b3.internal    | rejected |
    Then every B3 probe result matches its expectation

  Scenario: Clients can reach only the authorization proxy port
    Given a B3 probe task placed in the "ClientSG" security group
    When it runs the checks
      | check | token | target        | expect  |
      | tcp   | -     | mcp-auth:8000 | open    |
      | tcp   | -     | mcp-auth:8001 | blocked |
      | tcp   | -     | mcp-auth:8181 | blocked |
      | tcp   | -     | bank:8765     | blocked |
    Then every B3 probe result matches its expectation

  Scenario: A workload in the gateway's position cannot reach the database
    Given a B3 probe task placed in the "GatewaySG" security group
    When it runs the checks
      | check | token | target        | expect  |
      | tcp   | -     | bank:8765     | open    |
      | tcp   | -     | database:5432 | blocked |
    Then every B3 probe result matches its expectation

  Scenario: The legacy A4 MCP listener is retired
    When I read the legacy A4 MCP service
    Then it has zero running tasks

  Scenario: The B3 audit trail is complete and leak-free
    Given B3 log events from the last 60 minutes are collected
    Then the proxy log contains "allow" and "deny" events
    And the bank log contains audit events
    And no B3 log line contains the value of any B3 or identity secret
    And no B3 log line contains any of "eyJ, X-Internal-Service-Token, cursor=, /internal/v1/accounts/"
