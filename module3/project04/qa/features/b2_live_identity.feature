@identity @local
Feature: B2 identity enforcement with real Cognito tokens
  As a security reviewer
  I want the B2 authorization proxy tested with genuinely signed access tokens
  So that identity, policy and contract checks are proven against the real issuer, not only mocks

  Runs against a local B2 stack: OPA (Docker, 1.10.1) on 127.0.0.1:8181, the A4 MCP server on
  127.0.0.1:8001, and the B2 proxy on 127.0.0.1:8000 configured with the Cognito issuer, JWKS and
  the observer client ID as audience. Tokens come from the seir-m3-project04-identity stack:
    observer = entitled client (ledger_observer, account 1001)
    other    = second client; its tokens are validly signed but carry its own audience
    tampered = an observer token with account_ids edited after signing
    alg-none = an observer token re-headed as unsigned
  Token values are never printed. Covers B2 acceptance criteria 1-4 and 7.

  Background:
    Given the Cognito identity stack is deployed
    And the B2 proxy is running locally

  Scenario Outline: Requests are allowed or rejected by identity, policy and contract
    Given an "<token>" access token
    When it calls "<method>" with tool "<tool>" and arguments "<arguments>"
    Then the proxy answers HTTP <status>

    Examples: Entitled reads
      | token    | method     | tool                    | arguments                | status |
      | observer | tools/call | get_account_summary     | account_id=1001          | 200    |
      | observer | tools/call | get_transaction_history | account_id=1001 limit=2  | 200    |

    Examples: Policy denies accounts outside the token's entitlement
      | token    | method     | tool                | arguments       | status |
      | observer | tools/call | get_account_summary | account_id=9999 | 403    |
      | observer | tools/call | get_account_summary | account_id=1002 | 403    |

    Examples: Contract rejects tools, arguments and methods outside the allowlist
      | token    | method         | tool                | arguments                           | status |
      | observer | tools/call     | transfer_funds      | account_id=1001                     | 400    |
      | observer | tools/call     | get_account_summary | account_id=1001 sql=select          | 400    |
      | observer | tools/call     | get_account_summary | account_id=9999 role=fraud_investigator | 400 |
      | observer | resources/list | -                   | -                                   | 403    |

    Examples: Identity rejects tokens that are not valid for this gateway
      | token    | method     | tool                | arguments       | status |
      | other    | tools/call | get_account_summary | account_id=1001 | 401    |
      | tampered | tools/call | get_account_summary | account_id=9999 | 401    |
      | alg-none | tools/call | get_account_summary | account_id=1001 | 401    |
      | none     | tools/call | get_account_summary | account_id=1001 | 401    |

  Scenario: An MCP SDK client completes the read-only flow through the proxy
    Given an "observer" access token
    When an MCP SDK client lists tools and reads account 1001 and its history
    Then it sees exactly the two read tools and no tool errors

  Scenario: The proxy fails closed while OPA is down
    Given an "observer" access token
    When OPA is stopped and it calls "tools/call" with tool "get_account_summary" and arguments "account_id=1001"
    Then the proxy answers HTTP 503
    And after OPA restarts the same call answers HTTP 200
