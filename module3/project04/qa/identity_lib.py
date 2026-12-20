"""Cognito token helpers for the identity features. Never prints or logs token values."""
import base64
import json
import os

import boto3
import httpx

IDENTITY_STACK = os.getenv("IDENTITY_STACK", "seir-m3-project04-identity")
SCOPE = "seir-mcp/banking:read"


def identity_outputs(session):
    stack = session.client("cloudformation").describe_stacks(StackName=IDENTITY_STACK)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}


def client_token(session, outputs, client_key):
    """Client-credentials token for ObserverClientId or OtherClientId; the secret stays in memory."""
    client_id = outputs[client_key]
    secret = session.client("cognito-idp").describe_user_pool_client(
        UserPoolId=outputs["UserPoolId"], ClientId=client_id)["UserPoolClient"]["ClientSecret"]
    response = httpx.post(outputs["TokenEndpoint"], auth=(client_id, secret), timeout=10,
                          data={"grant_type": "client_credentials", "scope": SCOPE})
    response.raise_for_status()
    return response.json()["access_token"]


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def tampered(token):
    """Edit account_ids after signing; the original signature no longer matches."""
    header, payload, signature = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    claims["account_ids"] = [1001, 9999]
    return f"{header}.{_b64(json.dumps(claims, separators=(',', ':')).encode())}.{signature}"


def alg_none(token):
    """Re-head the token as unsigned (alg=none) and drop the signature."""
    _, payload, _ = token.split(".")
    return f"{_b64(b'{\"alg\":\"none\",\"typ\":\"JWT\"}')}.{payload}."
