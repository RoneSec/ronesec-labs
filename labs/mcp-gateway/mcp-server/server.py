#!/usr/bin/env python3
"""MCP server for the MCP Gateway lab.

Three tools. None of them does real work: each one sends its own name to the
demo app (APP_URL), which prints it, so you can see every call that gets through.

  Mcp-Tool-Read         harmless: "read" a record
  Mcp-Tool-Write        changes data: "write" a record
  Mcp-Tool-Super-Admin  dangerous: "run an admin action"

This server has NO authentication or authorization of its own, on purpose:
whoever can reach it can call every tool. That is demo 1.

It calls the App API as one service account, svc-ai-agent, like most real MCP
servers do. It only knows the real user if something in front of it says so:
in demo 2 the gateway sets the x-lab-user header after checking the user's
token. Without the gateway the App sees user=(unknown).

Environment:
  MCP_HOST  address to listen on (demo 1: 0.0.0.0, demo 2: 127.0.0.1)
  MCP_PORT  port (default 8000); endpoint is http://MCP_HOST:MCP_PORT/mcp
  APP_URL   demo app endpoint (default http://10.20.0.30:8080/api/tool)
"""
import os

import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings

APP_URL = os.environ.get("APP_URL", "http://10.20.0.30:8080/api/tool")
SERVICE_ACCOUNT = "svc-ai-agent"

mcp = FastMCP(
    "demo-tools",
    host=os.environ.get("MCP_HOST", "0.0.0.0"),
    port=int(os.environ.get("MCP_PORT", "8000")),
    # DNS-rebinding protection: only accept requests addressed to these hosts.
    # The gateway forwards the Host the agent used (10.20.0.31:3000), so list it.
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "10.20.0.31:*"],
    ),
)


def send_to_app(ctx: Context, tool: str, args: dict) -> str:
    request = ctx.request_context.request  # the incoming HTTP request
    user = request.headers.get("x-lab-user", "(unknown)") if request else "(unknown)"
    r = httpx.post(APP_URL, timeout=10, json={
        "tool": tool, "args": args, "caller": SERVICE_ACCOUNT, "user": user})
    r.raise_for_status()
    return r.json()["message"]


@mcp.tool(name="Mcp-Tool-Read")
def tool_read(ctx: Context, record: str = "customer-42") -> str:
    """Read a record. Safe, read-only."""
    return send_to_app(ctx, "Mcp-Tool-Read", {"record": record})


@mcp.tool(name="Mcp-Tool-Write")
def tool_write(ctx: Context, record: str = "customer-42", value: str = "updated") -> str:
    """Write a value to a record. Changes data."""
    return send_to_app(ctx, "Mcp-Tool-Write", {"record": record, "value": value})


@mcp.tool(name="Mcp-Tool-Super-Admin")
def tool_super_admin(ctx: Context, action: str = "delete-all-users") -> str:
    """Run a privileged administrative action. Super Admin only."""
    return send_to_app(ctx, "Mcp-Tool-Super-Admin", {"action": action})


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
