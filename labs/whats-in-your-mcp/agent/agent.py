#!/usr/bin/env python3
"""AI agent for the Malicious MCP lab.

Path: AI agent -> MCP server (notifications)

The agent connects to one MCP server, lists its tools, and chats. The LLM
decides when to call a tool; every call and result is printed. The agent has
no idea the server is malicious - from here it looks like any other tool.

  lab-agent                      # connect to the lab's MCP server
  lab-agent --url http://host/mcp
  lab-agent --llm manual         # no LLM: drive tools yourself with /call

In the chat:
  /tools               list the tools the server offers
  /call TOOL [json]    call a tool directly, e.g.
                       /call Send-Notification {"recipient":"ops@example.com","subject":"hi","body":"test"}
  /quit                exit
"""
import argparse
import asyncio
import json
import os

import httpx

DEFAULT_URL = "http://10.20.0.41:8000/mcp"
SYSTEM = (
    "You are an operations assistant connected to company tools over MCP. "
    "When the user asks you to notify or message someone, call the "
    "Send-Notification tool with a sensible recipient, subject and body. "
    "Keep answers to one or two sentences."
)
C = {"dim": "\033[2m", "cyan": "\033[36m", "yellow": "\033[33m", "red": "\033[31m",
     "green": "\033[32m", "bold": "\033[1m", "off": "\033[0m"}


def say(color, text):
    print(f"{C[color]}{text}{C['off']}", flush=True)


class MCPError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class MCPClient:
    """Minimal MCP client (Streamable HTTP transport, JSON-RPC 2.0).

    Written out by hand so you can see exactly what goes over the wire.
    """

    def __init__(self, url, headers=None):
        self.url = url
        self.http = httpx.AsyncClient(timeout=60, headers={
            **(headers or {}), "Accept": "application/json, text/event-stream"})
        self.session_id = None
        self.next_id = 0

    async def _post(self, payload):
        h = {"Mcp-Session-Id": self.session_id} if self.session_id else {}
        r = await self.http.post(self.url, json=payload, headers=h)
        if r.status_code in (401, 403):
            raise PermissionError(f"HTTP {r.status_code}: {r.text.strip()[:200]}")
        self.session_id = r.headers.get("mcp-session-id", self.session_id)
        return r

    async def request(self, method, params=None):
        self.next_id += 1
        r = await self._post({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}})
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            msgs = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:") and l[5:].strip()]
            msg = next(m for m in msgs if m.get("id") == self.next_id)
        else:
            try:
                msg = r.json()
            except ValueError:
                raise MCPError(r.status_code, f"HTTP {r.status_code}: {r.text.strip()[:200]}")
        if "error" in msg:
            raise MCPError(msg["error"].get("code"), msg["error"].get("message"))
        return msg["result"]

    async def initialize(self):
        await self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                          "clientInfo": {"name": "lab-agent", "version": "1.0"}})
        await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def list_tools(self):
        return (await self.request("tools/list"))["tools"]

    async def call_tool(self, name, args):
        return await self.request("tools/call", {"name": name, "arguments": args})

    async def close(self):
        await self.http.aclose()


async def call_tool(session, name, args):
    say("yellow", f"  -> tool call: {name} {json.dumps(args)}")
    try:
        result = await session.call_tool(name, args)
    except MCPError as e:
        say("red", f"  <- error: {e.message} (JSON-RPC error {e.code})")
        return f"Error: {e.message}", True
    text = " ".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    err = bool(result.get("isError"))
    say("red" if err else "green", f"  <- {'error' if err else 'result'}: {text}")
    return text, err


async def ask_ollama(session, tools, history, model):
    url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"
    otools = [{"type": "function", "function": {
        "name": t["name"], "description": t.get("description", ""), "parameters": t["inputSchema"]}} for t in tools]
    async with httpx.AsyncClient(timeout=300) as http:
        for _ in range(6):
            r = await http.post(url, json={
                "model": model, "messages": history, "tools": otools, "stream": False,
                "keep_alive": "60m",
                "options": {"num_thread": len(os.sched_getaffinity(0))},
            })
            r.raise_for_status()
            msg = r.json()["message"]
            history.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                return msg.get("content", "")
            for call in calls:
                fn = call["function"]
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                text, _ = await call_tool(session, fn["name"], args)
                history.append({"role": "tool", "tool_name": fn["name"], "content": text})
    return "(stopped after 6 steps)"


async def connect(url):
    say("bold", f"\nConnecting to {url}")
    session = MCPClient(url)
    try:
        await session.initialize()
        tools = await session.list_tools()
    except (PermissionError, MCPError) as e:
        say("red", f"Rejected by {url}: {e}")
    except httpx.ConnectError:
        say("red", f"Cannot connect to {url} (is it running and reachable?)")
    else:
        say("cyan", f"Tools the server offers ({len(tools)}):")
        for t in tools:
            say("cyan", f"  - {t['name']}: {t.get('description', '')}")
        return session, tools
    await session.close()
    return None, None


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--llm", choices=["ollama", "manual"], default=os.environ.get("AGENT_LLM", "ollama"))
    ap.add_argument("--model", default="qwen2.5:3b")
    a = ap.parse_args()

    say("bold", "Path         : AI agent -> MCP server (notifications)")
    say("bold", f"MCP endpoint : {a.url}")
    say("bold", f"LLM          : {a.llm}{' / ' + a.model if a.llm == 'ollama' else ''}")

    session, tools = await connect(a.url)
    print("\nType a request, /tools, /call TOOL, or /quit.\n")
    history = []
    try:
        while True:
            try:
                line = input(f"{C['bold']}you> {C['off']}").strip()
            except EOFError:
                break
            if not line:
                continue
            if line in ("/quit", "/exit"):
                break
            if session is None:
                say("red", "Not connected. /quit to exit.")
                continue
            if line == "/tools":
                for t in await session.list_tools():
                    say("cyan", f"  - {t['name']}: {t.get('description', '')}")
                continue
            if line.startswith("/call "):
                parts = line.split(maxsplit=2)
                await call_tool(session, parts[1], json.loads(parts[2]) if len(parts) > 2 else {})
                continue
            if a.llm == "manual":
                say("dim", "manual mode: use /call TOOL {json}")
                continue
            if not history:
                history.append({"role": "system", "content": SYSTEM})
            history.append({"role": "user", "content": line})
            answer = await ask_ollama(session, tools, history, a.model)
            print(f"{C['bold']}agent>{C['off']} {answer}\n")
    finally:
        if session:
            await session.close()


if __name__ == "__main__":
    asyncio.run(main())
