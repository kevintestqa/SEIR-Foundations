@static
Feature: Static regression checks for defects found during Project 04
  As the QA owner of the Project 04 lab
  I want every defect that reached a deployment or a live test turned into a fast, offline check
  So that the same mistakes are caught on every push, before anyone spends time or money deploying

  These checks read templates, Dockerfiles and source code, or import modules in a subprocess; no AWS,
  Docker or network access. Each scenario names the finding it guards against. Generic linting
  (cfn-lint) runs too, but it does not catch any of the project-specific defects below.

  Scenario: Every CloudFormation template passes cfn-lint without errors
    When cfn-lint checks every Project 04 template
    Then no template has an error-level finding

  Scenario Outline: A-record service registries never set ContainerName or ContainerPort (A1-F6, B3-F1)
    When I read the ECS services in "<template>"
    Then no service registry for an A-record discovery service sets ContainerName or ContainerPort

    Examples:
      | template                                  |
      | project04_gate_a4/infra/a4.yaml           |
      | project04_gate_b3/infra/a4.yaml           |
      | project04_gate_b3/infra/b3.yaml           |
      | project04_gate_b4/infra/a4.yaml           |
      | project04_gate_b4/infra/b3.yaml           |

  Scenario Outline: OPA images start with a log level OPA 1.x accepts (B2-F2, B3-F2)
    When I read the OPA command in "<dockerfile>"
    Then its log level is one of "debug, info, error"

    Examples:
      | dockerfile                        |
      | project04_gate_b3/Dockerfile.opa  |
      | project04_gate_b4/Dockerfile.opa  |

  Scenario Outline: Audit-emitting B3 entrypoints configure audit logging (A3-F1, B3-F3)
    When I read the entrypoint "<entrypoint>"
    Then it calls configure_audit_logging before serving

    Examples:
      | entrypoint                                   |
      | project04_gate_b3/b3/serve_proxy.py          |
      | project04_gate_b3/b3/serve_mcp_private.py    |
      | project04_gate_b3/b3/serve_bank_tls.py       |
      | project04_gate_b4/b3/serve_proxy.py          |
      | project04_gate_b4/b3/serve_mcp_private.py    |
      | project04_gate_b4/b3/serve_bank_tls.py       |

  Scenario Outline: After the MCP SDK loads, audit logs stay on and httpx request logs stay off (B3-F4)
    When the "<gate>" MCP server module is imported and its logging is configured
    Then audit loggers emit INFO and httpx does not

    Examples:
      | gate              |
      | project04_gate_b3 |
      | project04_gate_b4 |

  @known_gap
  Scenario: The A4 entrypoints enable INFO for every library, including httpx request lines (A4-F3)
    When the "project04_gate_a4" MCP server module is imported and its logging is configured
    Then httpx emits INFO

  Scenario Outline: The token verifier does not require nbf (B2-F1)
    When I read the required JWT claims in "<module>"
    Then "nbf" is not required and "exp", "iat", "aud", "iss" are

    Examples:
      | module                              |
      | project04_gate_b2/b2/identity.py    |
      | project04_gate_b3/b2/identity.py    |
      | project04_gate_b4/b2/identity.py    |

  Scenario Outline: Copied modules stay identical across gates
    When I compare "<first>" with "<second>"
    Then the two files are identical

    Examples:
      | first                                 | second                                |
      | project04_gate_b2/b2/identity.py      | project04_gate_b3/b2/identity.py      |
      | project04_gate_b3/b2/identity.py      | project04_gate_b4/b2/identity.py      |
      | project04_gate_b2/b2/proxy.py         | project04_gate_b4/b2/proxy.py         |
      | project04_gate_b3/b3/audit_logging.py | project04_gate_b4/b3/audit_logging.py |
      | project04_gate_b3/infra/b3.yaml       | project04_gate_b4/infra/b3.yaml       |
      | project04_gate_a4/infra/a4.yaml       | project04_gate_b3/infra/a4.yaml       |
      | project04_gate_c3/workflows/graph.py  | project04_gate_c4/workflows/graph.py  |

  Scenario Outline: No security group accepts inbound traffic from the whole internet
    When I read the security group ingress rules in "<template>"
    Then no ingress rule uses CIDR "0.0.0.0/0" or "::/0"

    Examples:
      | template                                     |
      | project04_gate_a4/infra/a4.yaml              |
      | project04_gate_b3/infra/b3.yaml              |
      | project04_gate_c4/infra/c4.yaml              |
      | ../seir_module3_lab03_gate02/infra/gate02.yaml |

  Scenario Outline: Every RDS instance is private and encrypted
    When I read the RDS instances in "<template>"
    Then each is not publicly accessible and has storage encryption enabled

    Examples:
      | template                                       |
      | project04_gate_c4/infra/c4.yaml                |
      | ../seir_module3_lab03_gate02/infra/gate02.yaml |
