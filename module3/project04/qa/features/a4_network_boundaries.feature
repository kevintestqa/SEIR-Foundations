@aws
Feature: A4 network boundaries
  As a security reviewer of the banking MCP gateway
  I want every A4 network path to be explicitly allowlisted
  So that a misused or compromised component cannot reach data it should not

  The intended paths are:
    smoke client (SmokeSG) -> MCP gateway (McpSG) :8000
    MCP gateway (McpSG)    -> bank read adapter (BankSG) :8765
    bank read adapter      -> RDS :5432
  Everything else must be closed. Covers A4 acceptance criteria 2, 3 and 4.

  Background:
    Given the A4 stack and the Lab 03 base stack are deployed

  Scenario Outline: Each A4 security group accepts only its intended caller
    When I read the ingress rules of the "<group>" security group
    Then the only ingress rule is "<rule>"

    Examples:
      | group  | rule                  |
      | McpSG  | tcp/8000 from SmokeSG |
      | BankSG | tcp/8765 from McpSG   |

  Scenario: The smoke client accepts no inbound traffic
    When I read the ingress rules of the "SmokeSG" security group
    Then there are no ingress rules

  Scenario: Only the bank adapter and the legacy Lab 03 app can reach RDS
    When I read the ingress rules of the database security group
    Then port 5432 is open only to "BankSG" and the Lab 03 task security group
    And neither "McpSG" nor "SmokeSG" appears as a source

  Scenario: The gateway has no network path to the database port
    When I read the egress rules of the "McpSG" security group
    Then no egress rule permits tcp/5432

  Scenario: A4 tasks are not reachable from the internet
    When I inspect the running tasks of the MCP and bank services
    Then each service has exactly one running task
    And no task network interface has a public IP address
    And every task subnet routes without an internet gateway

  Scenario: A4 adds no load balancer
    When I list the load balancers in the Lab 03 VPC
    Then the only load balancer is the legacy Lab 03 ALB
    And neither A4 service is attached to a load balancer
