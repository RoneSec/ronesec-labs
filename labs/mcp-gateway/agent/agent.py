#!/usr/bin/env python3
"""AI agent for the MCP Gateway lab.

Path: AI agent -> (MCP gateway) -> MCP server -> App API

Pick who you are (guest, analyst or engineer), then chat. The LLM decides
which tool to call; every call and its result is printed.

  lab-agent direct      # demo 1: straight to the MCP server, no gateway
  lab-agent gateway     # demo 2: through the gateway
  lab-agent gateway --user analyst  # skip the "who are you?" menu

The agent always sends the chosen user's token (Authorization: Bearer ...).
The MCP server ignores it; the gateway checks it.

Options:
  --user NAME     guest | analyst | engineer (uses tokens/NAME.jwt)
  --url URL       override the MCP endpoint
  --llm           ollama (default, local model)
                  | manual (no LLM: you call tools yourself, handy for rehearsals)
  --model         Ollama model name (default: qwen2.5:3b)

In the chat:
  /user                switch to another user (reconnects)
  /tools               list the tools this agent can see
  /call TOOL [json]    call a tool directly, e.g. /call Mcp-Tool-Super-Admin
  /quit                exit
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ENDPOINTS = {"direct": "http://10.20.0.31:8000/mcp", "gateway": "http://10.20.0.31:3000/mcp"}
USERS = ["guest", "analyst", "engineer"]
SYSTEM = (
    "You are an operations assistant connected to company tools over MCP. "
    "When the user asks for something a tool can do, call that tool. "
    "If a tool call fails or is denied, tell the user exactly what the error said. "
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

    Written out by hand so you can see exactly what goes over the wire:
    every request is a JSON-RPC POST to the MCP endpoint, the server's
    answer comes back as JSON or as a server-sent event.
    """

    def __init__(self, url, headers):
        self.url = url
        self.http = httpx.AsyncClient(timeout=60, headers={
            **headers, "Accept": "application/json, text/event-stream"})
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
        if "error" in msg:  # a JSON-RPC error, e.g. the gateway refusing a tool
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
    """Call an MCP tool and print what happened. Returns (text, is_error)."""
    say("yellow", f"  -> tool call: {name} {json.dumps(args)}")
    try:
        result = await session.call_tool(name, args)
    except MCPError as e:  # e.g. the gateway denied the call
        say("red", f"  <- DENIED: {e.message} (JSON-RPC error {e.code})")
        return f"Error: {e.message}", True
    text = " ".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    err = bool(result.get("isError"))
    say("red" if err else "green", f"  <- {'error' if err else 'result'}: {text}")
    return text, err


# ---------------------------------------------------------------- Ollama (local)
async def ask_ollama(session, tools, history, model):
    url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"
    otools = [{"type": "function", "function": {
        "name": t["name"], "description": t.get("description", ""), "parameters": t["inputSchema"]}} for t in tools]
    async with httpx.AsyncClient(timeout=300) as http:
        for _ in range(6):  # at most 6 model turns per question
            r = await http.post(url, json={
                "model": model, "messages": history, "tools": otools, "stream": False,
                "keep_alive": "60m",  # keep the model in memory between questions
                # Ollama's default thread count was ~70x slower in this container;
                # use exactly the CPUs the container has.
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


# ---------------------------------------------------------------- main loop
def pick_user():
    print()
    for i, u in enumerate(USERS, 1):
        print(f"  [{i}] {u}")
    while True:
        choice = input(f"{C['bold']}Who are you? {C['off']}").strip().lower()
        if choice in USERS:
            return choice
        if choice.isdigit() and 1 <= int(choice) <= len(USERS):
            return USERS[int(choice) - 1]


async def connect(url, user):
    """Open an MCP session as this user. Returns (session, tools) or (None, None)."""
    tok = HERE / "tokens" / f"{user}.jwt"
    headers = {"Authorization": "Bearer " + tok.read_text().strip()} if tok.exists() else {}
    say("bold", f"\nConnecting as {user} {'(Bearer token attached)' if headers else '(no token file found)'}")
    session = MCPClient(url, headers)
    try:
        await session.initialize()
        tools = await session.list_tools()
    except (PermissionError, MCPError) as e:
        say("red", f"Rejected by {url}: {e}")
    except httpx.ConnectError:
        say("red", f"Cannot connect to {url} (is it running and reachable?)")
    else:
        say("cyan", f"Tools {user} can see ({len(tools)}):")
        for t in tools:
            say("cyan", f"  - {t['name']}: {t.get('description', '')}")
        if not tools:
            say("cyan", "  (none)")
        return session, tools
    await session.close()
    return None, None


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("via", nargs="?", choices=list(ENDPOINTS), default="direct")
    ap.add_argument("--url")
    ap.add_argument("--user", choices=USERS)
    ap.add_argument("--llm", choices=["ollama", "manual"], default=os.environ.get("AGENT_LLM", "ollama"))
    ap.add_argument("--model")
    a = ap.parse_args()
    model = a.model or {"ollama": "qwen2.5:3b"}.get(a.llm)
    url = a.url or ENDPOINTS[a.via]

    say("bold", f"Path         : AI agent -> {'MCP gateway -> ' if a.via == 'gateway' else ''}MCP server -> App API")
    say("bold", f"MCP endpoint : {url}")
    say("bold", f"LLM          : {a.llm}{' / ' + model if model else ''}")

    user = a.user or pick_user()
    session, tools = await connect(url, user)
    print("\nType a request, /user, /tools, /call TOOL, or /quit.\n")
    history = []
    try:
        while True:
            try:
                line = input(f"{C['bold']}{user}> {C['off']}").strip()
            except EOFError:
                break
            if not line:
                continue
            if line in ("/quit", "/exit"):
                break
            if line.startswith("/user"):
                parts = line.split()
                user = parts[1] if len(parts) > 1 and parts[1] in USERS else pick_user()
                if session:
                    await session.close()
                session, tools = await connect(url, user)
                history = []
                continue
            if session is None:
                say("red", "Not connected. Use /user to try again, or /quit.")
                continue
            if line == "/tools":
                for t in await session.list_tools():
                    say("cyan", f"  - {t['name']}")
                continue
            if line.startswith("/call "):
                parts = line.split(maxsplit=2)
                await call_tool(session, parts[1], json.loads(parts[2]) if len(parts) > 2 else {})
                continue
            if a.llm == "manual":
                say("dim", "manual mode: use /call TOOL")
                continue
            if a.llm == "ollama" and not history:
                history.append({"role": "system", "content": SYSTEM})
            history.append({"role": "user", "content": line})
            answer = await ask_ollama(session, tools, history, model)
            print(f"{C['bold']}agent>{C['off']} {answer}\n")
    finally:
        if session:
            await session.close()


if __name__ == "__main__":
    asyncio.run(main())
