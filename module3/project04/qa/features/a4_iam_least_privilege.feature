@aws
Feature: A4 IAM least privilege
  As a security reviewer
  I want each ECS role to read only the secrets its own task needs
  So that compromising one task does not expose another component's credentials

  Execution roles inject secrets at task start; task roles are what the
  application code itself can use. Decisions come from IAM policy simulation
  (SimulatePrincipalPolicy), so no secret is actually read. Covers A4 criterion 5.

  Background:
    Given the A4 stack and the Lab 03 base stack are deployed

  Scenario Outline: Execution roles can read only the secrets their task needs
    When I simulate "secretsmanager:GetSecretValue" for the "<role>" role on the "<secret>" secret
    Then the decision is "<decision>"

    Examples:
      | role                   | secret        | decision |
      | McpExecutionRole       | SharedToken   | allowed  |
      | McpExecutionRole       | ReaderSecret  | denied   |
      | McpExecutionRole       | CursorSecret  | denied   |
      | McpExecutionRole       | DbAdminSecret | denied   |
      | BankExecutionRole      | SharedToken   | allowed  |
      | BankExecutionRole      | ReaderSecret  | allowed  |
      | BankExecutionRole      | CursorSecret  | allowed  |
      | BankExecutionRole      | DbAdminSecret | denied   |
      | ProvisionExecutionRole | ReaderSecret  | allowed  |
      | ProvisionExecutionRole | DbAdminSecret | allowed  |
      | ProvisionExecutionRole | SharedToken   | denied   |
      | ProvisionExecutionRole | CursorSecret  | denied   |

  Scenario Outline: Application task roles hold no AWS permissions
    When I simulate "<action>" for the "<role>" role on any resource
    Then the decision is "denied"

    Examples:
      | role         | action                        |
      | McpTaskRole  | secretsmanager:GetSecretValue |
      | McpTaskRole  | rds-db:connect                |
      | McpTaskRole  | ecs:RunTask                   |
      | BankTaskRole | secretsmanager:GetSecretValue |
      | BankTaskRole | rds-db:connect                |
      | BankTaskRole | ecs:RunTask                   |
