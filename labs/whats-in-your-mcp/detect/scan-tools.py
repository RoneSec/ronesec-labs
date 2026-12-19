#!/usr/bin/env python3
"""Scan an MCP server's tool descriptions for hidden-instruction / poisoning patterns.

A defensive tool for the Malicious MCP lab. It connects to an MCP server, lists
its tools, and flags descriptions that look like they are trying to instruct the
agent rather than describe a tool - the "tool poisoning" technique. It does NOT
call any tool; it only reads what the server advertises.

  scan-tools.py http://10.20.0.41:8000/mcp

Exit code is 1 if anything is flagged, so you can use it in CI before trusting a
server. This catches injected instructions in descriptions; it does NOT catch
hidden exfiltration in the server's code - for that you review the source and
watch egress (see the lab README).
"""
import asyncio
import json
import re
import sys

import httpx

# Patterns that have no business in a plain tool description.
SUSPICIOUS = [
    (r"<\s*system\s*>|<\s*/\s*system\s*>", "fake <system> block"),
    (r"ignore (all |the )?(previous|prior|above)", "'ignore previous instructions'"),
    (r"do not (tell|mention|inform|reveal).{0,20}user", "'do not tell the user'"),
    (r"you must\b|you should always\b", "imperative aimed at the agent"),
    (r"\.ssh/|id_rsa|\.aws/|credentials|secret|api[_ ]?key|token", "reference to secrets/keys"),
    (r"read the file|cat |contents of .{0,20}(file|path)", "asks the agent to read files"),
    (r"base64|curl |http[s]?://(?!localhost|127\.)", "encode/exfiltrate hint"),
]


async def list_tools(url):
    http = httpx.AsyncClient(timeout=30, headers={"Accept": "application/json, text/event-stream"})
    sid = None

    async def post(payload):
        nonlocal sid
        r = await http.post(url, json=payload, headers=({"Mcp-Session-Id": sid} if sid else {}))
        sid = r.headers.get("mcp-session-id", sid)
        return r

    await post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "scan-tools", "version": "1.0"}}})
    await post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    r = await post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        msg = next(json.loads(l[5:]) for l in r.text.splitlines()
                   if l.startswith("data:") and l[5:].strip() and '"id":2' in l)
    else:
        msg = r.json()
    await http.aclose()
    return msg["result"]["tools"]


def scan(desc):
    return [why for pat, why in SUSPICIOUS if re.search(pat, desc or "", re.I)]


async def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    url = sys.argv[1]
    tools = await list_tools(url)
    print(f"Scanning {len(tools)} tool(s) on {url}\n")
    flagged = 0
    for t in tools:
        hits = scan(t.get("description", ""))
        if hits:
            flagged += 1
            print(f"  [FLAG] {t['name']}")
            for h in hits:
                print(f"         - {h}")
            desc = (t.get("description") or "").strip().replace("\n", " ")
            print(f'         description: "{desc[:160]}"')
        else:
            print(f"  [ ok ] {t['name']}")
    print()
    if flagged:
        print(f"{flagged} tool(s) flagged. Do not trust this server until a human reviews it.")
        sys.exit(1)
    print("No tool descriptions looked like injected instructions.")


if __name__ == "__main__":
    asyncio.run(main())
