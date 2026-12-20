"""Steps for features/b2_live_identity.feature (local B2 stack + real Cognito tokens)."""
import asyncio
import json
import os
import re
import subprocess
import time

import httpx
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from identity_lib import alg_none, client_token, identity_outputs, tampered

scenarios("b2_live_identity.feature")

PROXY = os.getenv("B2_PROXY_URL", "http://127.0.0.1:8000")
OPA_CONTAINER = os.getenv("B2_OPA_CONTAINER", "seir-b2-opa")
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def identity(aws):
    try:
        outputs = identity_outputs(aws)
    except Exception:
        pytest.skip("Cognito identity stack is not deployed")
    return {"outputs": outputs, "observer": client_token(aws, outputs, "ObserverClientId"),
            "other": client_token(aws, outputs, "OtherClientId")}


def _parse_arguments(text):
    if text == "-":
        return {}
    args = {}
    for pair in text.split():
        key, value = pair.split("=", 1)
        args[key] = int(value) if re.fullmatch(r"-?\d+", value) else value
    return args


def _call(token, method, tool, arguments):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if method == "tools/call":
        body["params"] = {"name": tool, "arguments": _parse_arguments(arguments)}
    headers = HEADERS | ({"Authorization": f"Bearer {token}"} if token else {})
    return httpx.post(f"{PROXY}/mcp", headers=headers, json=body, timeout=15).status_code


@given("the Cognito identity stack is deployed")
def identity_deployed(identity):
    assert identity["outputs"]["Issuer"].startswith("https://cognito-idp.")


@given("the B2 proxy is running locally")
def proxy_running():
    try:
        assert httpx.get(f"{PROXY}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        pytest.skip(f"B2 proxy not reachable at {PROXY}")


@given(parsers.parse('an "{kind}" access token'), target_fixture="token")
def access_token(identity, kind):
    return {"observer": identity["observer"], "other": identity["other"],
            "tampered": tampered(identity["observer"]), "alg-none": alg_none(identity["observer"]),
            "none": None}[kind]


@when(parsers.parse('it calls "{method}" with tool "{tool}" and arguments "{arguments}"'),
      target_fixture="status")
def call_proxy(token, method, tool, arguments):
    return _call(token, method, tool, arguments)


@then(parsers.parse("the proxy answers HTTP {expected:d}"))
def answers(status, expected):
    assert status == expected


@when("an MCP SDK client lists tools and reads account 1001 and its history", target_fixture="sdk_result")
def sdk_flow(token):
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async def flow():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=15) as http:
            async with streamable_http_client(f"{PROXY}/mcp", http_client=http, terminate_on_close=False) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    tools = sorted(t.name for t in (await session.list_tools()).tools)
                    summary = await session.call_tool("get_account_summary", {"account_id": 1001})
                    history = await session.call_tool("get_transaction_history", {"account_id": 1001, "limit": 2})
                    return {"tools": tools, "errors": [summary.is_error, history.is_error]}
    return asyncio.run(flow())


@then("it sees exactly the two read tools and no tool errors")
def sdk_ok(sdk_result):
    assert sdk_result == {"tools": ["get_account_summary", "get_transaction_history"], "errors": [False, False]}


@when(parsers.parse('OPA is stopped and it calls "{method}" with tool "{tool}" and arguments "{arguments}"'),
      target_fixture="status")
def call_with_opa_down(token, method, tool, arguments, request):
    subprocess.run(["docker", "stop", "-t", "1", OPA_CONTAINER], check=True, capture_output=True)
    request.addfinalizer(lambda: subprocess.run(["docker", "start", OPA_CONTAINER], capture_output=True))
    request.node.retry_call = (token, method, tool, arguments)
    return _call(token, method, tool, arguments)


@then("after OPA restarts the same call answers HTTP 200")
def recovers(request):
    subprocess.run(["docker", "start", OPA_CONTAINER], check=True, capture_output=True)
    for _ in range(10):
        try:
            if httpx.get("http://127.0.0.1:8181/health", timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    assert _call(*request.node.retry_call) == 200
