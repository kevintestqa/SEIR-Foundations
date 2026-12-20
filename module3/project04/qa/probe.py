"""In-VPC probe. Runs as `python -c <this source> '<json checks>'` inside a one-off A4 task.

Prints one JSON line per check and exits 1 if any result differs from its expectation.
Uses only what the MCP image already contains (stdlib, httpx, mcp) and never sends credentials.
"""
import asyncio
import json
import socket
import sys


def tcp(c):
    try:
        socket.create_connection((c["host"], c["port"]), timeout=5).close()
        return "open"
    except socket.timeout:
        return "blocked"
    except OSError as e:
        return f"error:{type(e).__name__}"


def http(c):
    import httpx
    try:
        return httpx.get(c["url"], timeout=5, follow_redirects=False, trust_env=False).status_code
    except httpx.HTTPError as e:
        return f"error:{type(e).__name__}"


async def mcp_tools(c):
    from mcp import Client
    async with Client(c["url"]) as client:
        return sorted(t.name for t in (await client.list_tools()).tools)


async def mcp_call(c):
    from mcp import Client
    async with Client(c["url"]) as client:
        result = await client.call_tool(c["tool"], c["args"])
        return "error" if result.is_error else "ok"


CHECKS = {"tcp": tcp, "http": http, "mcp_tools": mcp_tools, "mcp_call": mcp_call}


async def main(checks):
    failed = 0
    for c in checks:
        fn = CHECKS[c["check"]]
        try:
            got = await fn(c) if asyncio.iscoroutinefunction(fn) else fn(c)
        except Exception as e:
            got = f"raised:{type(e).__name__}"
        # A tool error may surface as an MCPError instead of an is_error result.
        ok = got == c["expect"] or (c["check"] == "mcp_call" and c["expect"] == "error" and got == "raised:MCPError")
        failed += not ok
        print(json.dumps({k: v for k, v in c.items() if k != "url"} | {"got": got, "pass": ok}), flush=True)
    sys.exit(1 if failed else 0)


asyncio.run(main(json.loads(sys.argv[1])))
