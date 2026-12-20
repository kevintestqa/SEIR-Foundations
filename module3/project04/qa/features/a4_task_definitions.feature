@aws
Feature: A4 task definitions keep credentials where they belong
  As a security reviewer
  I want to confirm what each running task is actually given
  So that the "no database credential in the gateway" design holds in the deployed system

  Reads the task definition each ECS service is running right now, not the template.
  Covers A4 criteria 1 and 5.

  Background:
    Given the A4 stack and the Lab 03 base stack are deployed

  Scenario: The gateway task holds no database credential
    Given the running task definition of the "mcp" service
    Then its container secrets are exactly "BANK_READ_TOKEN"
    And its environment contains no database settings

  Scenario: The bank adapter holds only the read-only database credential
    Given the running task definition of the "bank" service
    Then its container secrets are exactly "BANK_READ_TOKEN, CURSOR_SIGNING_KEY, DB_READ_PASSWORD"

  Scenario Outline: Service images are pinned by digest
    Given the running task definition of the "<service>" service
    Then its image is referenced by sha256 digest

    Examples:
      | service |
      | mcp     |
      | bank    |

  Scenario Outline: A4 image repositories are immutable and scanned
    When I describe the "<repository>" ECR repository
    Then tags are immutable and scan on push is enabled

    Examples:
      | repository             |
      | seir-project04-mcp-a4  |
      | seir-project04-bank-a4 |
