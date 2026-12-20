"""B3 in-VPC probe. Runs as `python -c <this source> '<json checks>'` in a one-off task (B3 gateway image).

Tokens come from Cognito using client credentials injected by ECS (CLIENTS_JSON); the lab CA comes from
the B3 TLS secret (CA_PEM). Prints one JSON line per check, never a token; exits 1 on any mismatch.
"""
import asyncio
import base64
import json
import os
import socket
import ssl
import sys
import tempfile

import httpx

HOST = "mcp-auth.seir-b3.internal"
URL = f"https://{HOST}:8000/mcp"
CA = None
TOKENS = {}


def ca_file():
    global CA
    if CA is None:
        handle = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
        handle.write(os.environ["CA_PEM"])
        handle.close()
        CA = handle.name
    return CA


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def token(kind):
    if kind == "none":
        return None
    if not TOKENS:
        creds = json.loads(os.environ["CLIENTS_JSON"])
        for who in ("observer", "other"):
            r = httpx.post(creds["token_endpoint"], auth=(creds[f"{who}_id"], creds[f"{who}_secret"]), timeout=10,
                           data={"grant_type": "client_credentials", "scope": "seir-mcp/banking:read"})
            r.raise_for_status()
            TOKENS[who] = r.json()["access_token"]
        header, payload, signature = TOKENS["observer"].split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        claims["account_ids"] = [1001, 9999]
        TOKENS["tampered"] = f"{header}.{b64(json.dumps(claims).encode())}.{signature}"
        TOKENS["alg-none"] = f"{b64(json.dumps({'alg': 'none'}).encode())}.{payload}."
    return TOKENS[kind]


def call(c):
    tok = token(c["token"])
    body = {"jsonrpc": "2.0", "id": 1, "method": c.get("method", "tools/call")}
    if body["method"] == "tools/call":
        body["params"] = {"name": c["tool"], "arguments": c["args"]}
    headers = {"Accept": "application/json, text/event-stream"} | ({"Authorization": f"Bearer {tok}"} if tok else {})
    return httpx.post(URL, json=body, headers=headers, verify=ca_file(), timeout=15).status_code


def tls(c):
    context = ssl.create_default_context(cafile=None if c["ca"] == "system" else ca_file())
    try:
        with socket.create_connection((socket.gethostbyname(HOST), 8000), 5) as raw:
            with context.wrap_socket(raw, server_hostname=c["sni"]):
                return "ok"
    except ssl.SSLError:
        return "rejected"


def tcp(c):
    try:
        socket.create_connection((c["host"], c["port"]), timeout=5).close()
        return "open"
    except socket.timeout:
        return "blocked"
    except OSError as e:
        return f"error:{type(e).__name__}"


async def mcp(c):
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    headers = {"Authorization": f"Bearer {token('observer')}"}
    async with httpx2.AsyncClient(headers=headers, verify=ca_file(), timeout=15) as http:
        async with streamable_http_client(URL, http_client=http, terminate_on_close=False) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                tools = sorted(t.name for t in (await session.list_tools()).tools)
                summary = await session.call_tool("get_account_summary", {"account_id": 1001})
                history = await session.call_tool("get_transaction_history", {"account_id": 1001, "limit": 2})
                ok = tools == ["get_account_summary", "get_transaction_history"] and not (summary.is_error or history.is_error)
                return "ok" if ok else f"tools={tools} errors={[summary.is_error, history.is_error]}"


CHECKS = {"call": call, "tls": tls, "tcp": tcp, "mcp": mcp}


async def main(checks):
    failed = 0
    for c in checks:
        fn = CHECKS[c["check"]]
        try:
            got = await fn(c) if asyncio.iscoroutinefunction(fn) else fn(c)
        except Exception as e:
            got = f"raised:{type(e).__name__}"
        ok = got == c["expect"]
        failed += not ok
        print(json.dumps({k: v for k, v in c.items() if k != "args"} | {"got": got, "pass": ok}), flush=True)
    sys.exit(1 if failed else 0)


asyncio.run(main(json.loads(sys.argv[1])))
