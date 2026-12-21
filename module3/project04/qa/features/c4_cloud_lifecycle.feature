@aws @gate_c4
Feature: C4 durable incident lifecycle on ECS with PostgreSQL checkpoints
  As a security reviewer of the deployed incident workflow
  I want every lifecycle step to run as a separate ECS task against the separate checkpoint database
  So that durability, single-writer safety, credential separation and isolation are proven in AWS

  Tasks run from the C4 IncidentTask definition in the Lab 03 private subnet with the C4 TaskSG,
  exactly as scripts/run_task.sh launches them; output is read from the C4 CloudWatch log group.
  The lifecycle scenarios run in file order against the fixture incident (eb5e6a8c-…), which can
  start only once per checkpoint database. The known_gap scenario uses its own random incident ID.
  Covers the C4 README definition of done.

  Background:
    Given the C4 stack is deployed with the checkpoint schema migrated

  Scenario: Two concurrent start tasks for the same incident create exactly one case
    When two start tasks for the fixture incident are launched at the same time
    Then exactly one start task exits 0 with status "AWAITING_REVIEW"
    And the other start task is refused

  Scenario: The paused case survives task replacement
    When an inspect task runs for the fixture incident
    Then it ran in a different task than the winning start
    And it reports status "AWAITING_REVIEW" with pending node "human_review"

  Scenario: A rejection closes the case once and the incident cannot be restarted
    When a resume task rejects the fixture incident as reviewer "instructor"
    Then it reports status "REJECTED" with no executed actions
    And a second resume task is refused with "terminal case cannot resume"
    And a new start task for the fixture incident is refused with "already exists"

  Scenario: The runtime task holds only the workflow credential
    When I read the C4 task definitions
    Then the incident task's only secret is "CHECKPOINT_PASSWORD"
    And the database master secret is injected only into the provision task

  Scenario: The incident task reaches only its own database
    When a network probe runs in the incident task
    Then the checkpoint database is "open" and the banking database is "blocked"

  @known_gap
  Scenario: A task holding the runtime credential closes a paused HIGH case without review
    When a graph probe in the incident task restarts a paused HIGH case with LOW severity
    Then the probe's first status was "AWAITING_REVIEW" and its final status is "COMPLETED"
    And the probed case was never reviewed
