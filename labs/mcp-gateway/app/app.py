#!/usr/bin/env python3
"""Demo "backend app" for the MCP Gateway lab.

The MCP server calls this app whenever one of its tools runs. The app does
nothing real: it records which tool was called and shows it on a web page,
so you can see on screen exactly what reached the backend.

  POST /api/tool   {"tool": "...", "args": {...}, "caller": "...", "user": "..."}
                   record a tool call. caller = the service account that called
                   the API, user = the human it acted for, if known.
  GET  /api/log    recorded calls as JSON
  POST /api/clear  forget recorded calls
  GET  /           live web page (refreshes every second)

Standard library only. Listens on 0.0.0.0:8080 (APP_PORT to change).
"""
import html
import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("APP_PORT", "8080"))
CALLS = []
LOCK = threading.Lock()

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Demo App - MCP requests</title>
<meta http-equiv="refresh" content="1">
<style>
 body {{ font-family: system-ui, sans-serif; background:#0f172a; color:#e2e8f0; margin:2rem; }}
 h1 {{ font-size:1.6rem; margin:0 0 .3rem }} p.sub {{ color:#94a3b8; margin:0 0 1.5rem }}
 table {{ border-collapse:collapse; width:100%; font-size:1.25rem }}
 th, td {{ text-align:left; padding:.6rem .8rem; border-bottom:1px solid #334155 }}
 th {{ color:#94a3b8; font-weight:500; font-size:1rem }}
 .tool {{ font-weight:700; font-family: ui-monospace, monospace }}
 .read {{ color:#4ade80 }} .write {{ color:#facc15 }} .admin {{ color:#f87171 }}
 .empty {{ color:#64748b; padding:2rem 0 }}
 .unknown {{ color:#f87171; font-style:italic }} .user {{ color:#38bdf8; font-weight:600 }}
</style></head><body>
<h1>Demo App: tool requests received</h1>
<p class="sub">Every row is a request the MCP server sent to this app. Newest first.</p>
<table><tr><th>Time</th><th>Tool</th><th>Caller</th><th>User</th><th>Arguments</th></tr>
{rows}
</table></body></html>"""


def css_class(tool):
    t = tool.lower()
    return "admin" if "admin" in t else "write" if "write" in t else "read"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/log":
            with LOCK:
                return self._send(200, json.dumps(CALLS, indent=2))
        if self.path in ("/", "/index.html"):
            with LOCK:
                rows = "".join(
                    f'<tr><td>{c["time"]}</td>'
                    f'<td class="tool {css_class(c["tool"])}">{html.escape(c["tool"])}</td>'
                    f'<td>{html.escape(c["caller"])}</td>'
                    f'<td class="{"unknown" if c["user"] == "(unknown)" else "user"}">{html.escape(c["user"])}</td>'
                    f'<td>{html.escape(json.dumps(c["args"]))}</td></tr>'
                    for c in reversed(CALLS)
                ) or '<tr><td colspan="5" class="empty">No requests yet.</td></tr>'
            return self._send(200, PAGE.format(rows=rows), "text/html; charset=utf-8")
        self._send(404, '{"error": "not found"}')

    def do_POST(self):
        if self.path == "/api/clear":
            with LOCK:
                CALLS.clear()
            print("--- log cleared ---", flush=True)
            return self._send(200, '{"ok": true}')
        if self.path != "/api/tool":
            return self._send(404, '{"error": "not found"}')
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            tool = str(body["tool"])
        except (ValueError, KeyError):
            return self._send(400, '{"error": "expected JSON with a \\"tool\\" field"}')
        call = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "tool": tool,
            "args": body.get("args", {}),
            "caller": str(body.get("caller", "(none)")),
            "user": str(body.get("user", "(unknown)")),
            "from": self.client_address[0],
        }
        with LOCK:
            CALLS.append(call)
            del CALLS[:-200]
        # This line is what you watch in the terminal: journalctl -fu demo-app
        print(f"[{call['time']}] TOOL CALLED: {tool}  caller={call['caller']} user={call['user']}  "
              f"args={json.dumps(call['args'])}  from={call['from']}", flush=True)
        self._send(200, json.dumps({"ok": True, "message": f"App received {tool}"}))

    def log_message(self, *args):  # keep the journal to tool calls only
        pass


if __name__ == "__main__":
    print(f"Demo app listening on 0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
