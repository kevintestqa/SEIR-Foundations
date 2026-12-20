# Project 04 Gate B identity — Cognito M2M token issuer

**Student addition, not course material.** Implements the Gate B1 decision (see
`project04_gate_b1/B1_REVIEW.md`): an Amazon Cognito user pool that issues RS256 JWT access tokens
with the claims the B2/B3 verifier and OPA policy require.

## What `cognito.yaml` creates

| Resource | Purpose |
|---|---|
| User pool `seir-project04-gate-b` (Essentials) | Token issuer. No human users; machine-to-machine only |
| Domain | Hosts the `/oauth2/token` endpoint |
| Resource server `seir-mcp`, scope `banking:read` | The gateway's API and its read scope |
| App client `seir-b-observer` | Entitled client: `ledger_observer`, account 1001 |
| App client `seir-b-other` | Validly signed tokens for a different audience (negative tests) |
| Lambda (pre token generation, event V3) | Adds `aud` (= calling client ID), `roles`, `account_ids`, and the bare `banking:read` scope when `seir-mcp/banking:read` was granted |

Entitlements live in the Lambda's `CLAIMS_BY_CLIENT_NAME` environment variable, keyed by client name.
Unknown clients get no roles and no accounts, so OPA denies them.

## Deploy, use, remove

```bash
aws cloudformation deploy --region us-east-1 --stack-name seir-m3-project04-identity \
  --template-file cognito.yaml --capabilities CAPABILITY_IAM \
  --parameter-overrides DomainPrefix=seir-p04-$(openssl rand -hex 3)

# Gateway configuration comes from the stack outputs:
#   MCP_ISSUER = Issuer, MCP_JWKS_URL = JwksUrl, MCP_AUDIENCE = ObserverClientId

aws cloudformation delete-stack --region us-east-1 --stack-name seir-m3-project04-identity
```

Client secrets stay in Cognito; read them with `describe-user-pool-client` only when requesting a
token, and never print them. `qa/identity_lib.py` shows the pattern.

## Cost

No human users means no monthly active users. Since November 2025 Cognito does not charge per M2M app
client, only per successful token request, so an idle pool costs effectively nothing. The Lambda runs
once per token.

## Known limits

- Cognito only allows `aud` equal to the calling app client ID, so the gateway's audience is a client
  ID rather than a resource URL (B1-F1).
- Cognito M2M access tokens carry no `nbf` claim. The B2/B3/B4 verifier was changed to validate `nbf`
  when present instead of requiring it (B2-F1).
