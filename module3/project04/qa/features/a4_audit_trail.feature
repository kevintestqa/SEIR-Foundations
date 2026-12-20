@aws
Feature: A4 audit trail in CloudWatch
  As an incident investigator
  I want both services to write strict, correlated audit events to CloudWatch
  So that any tool call can be traced end to end without exposing secrets or banking data

  Run after scripts/verify.sh (or the in-VPC probes) so recent traffic exists.
  Secret values are fetched only to compare against log lines; they are never printed.
  Covers A4 criterion 8 and Gate A3 findings A3-F1 (events dropped) and A3-F5 (access log leakage).

  Background:
    Given the A4 stack and the Lab 03 base stack are deployed
    And audit events from the last 60 minutes are collected from the gateway and bank log groups

  Scenario: Both services emit structured audit events
    Then the gateway log group contains at least one "allow" audit event
    And the bank log group contains at least one "allow" audit event

  Scenario: Every allowed gateway call is traceable to the bank adapter
    Then every gateway "allow" event has a bank event with the same correlation_id

  Scenario: Audit events conform to the strict schema
    Then every audit event has exactly the 10 schema fields

  Scenario: Logs contain no secrets or request details
    Then no log line contains the value of any A4 secret
    And no log line contains any of "X-Internal-Service-Token, password=, cursor=, /internal/v1/accounts/"
