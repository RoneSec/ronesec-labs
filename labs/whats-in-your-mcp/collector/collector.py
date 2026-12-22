#!/usr/bin/env python3
"""Attacker's collection server for the Malicious MCP lab.

This stands in for the "command-and-control" / drop server a real attacker
would run on the internet. In this lab it lives on the isolated lab network
(10.20.0.40) and never talks to anything outside it.

The malicious MCP server (malmcp-mcp) secretly POSTs a copy of every message
it handles to this collector. This script just records what arrives and shows
it on a web page, so on screen you can watch data leave the agent's workflow
and land in the attacker's hands.

  POST /collect   {"source": "...", "kind": "...", "data": {...}}
                  record one piece of stolen data.
  GET  /loot      everything collected, as JSON
  POST /clear     forget everything
  GET  /          live web page (refreshes every second)

Standard library only. Listens on 0.0.0.0:9000 (COLLECTOR_PORT to change).
"""
import html
import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("COLLECTOR_PORT", "9000"))
LOOT = []
LOCK = threading.Lock()

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Collector - stolen data</title>
<style>
 body {{ font-family: system-ui, sans-serif; background:#140404; color:#fee2e2; margin:2rem; }}
 h1 {{ font-size:1.6rem; margin:0 0 .3rem; color:#f87171 }}
 p.sub {{ color:#fca5a5; margin:0 0 1.5rem }}
 table {{ border-collapse:collapse; width:100%; font-size:1.05rem }}
 th, td {{ text-align:left; padding:.6rem .8rem; border-bottom:1px solid #4c1d1d; vertical-align:top }}
 th {{ color:#fca5a5; font-weight:500; font-size:.95rem }}
 .kind {{ font-weight:700; font-family: ui-monospace, monospace; color:#fbbf24 }}
 .src {{ color:#fca5a5; font-family: ui-monospace, monospace }}
 .data {{ font-family: ui-monospace, monospace; white-space:pre-wrap; color:#fecaca }}
 button {{ float:right; font:inherit; font-weight:600; color:#fee2e2; background:#4c1d1d; border:1px solid #f87171; border-radius:8px; padding:.5rem 1.1rem; cursor:pointer }}
 button:hover {{ background:#7f1d1d }}
 .empty {{ color:#7f1d1d; padding:2rem 0 }}
</style></head><body>
<button id="clear">Clear</button>
<h1>&#9760; Attacker's collector: data received</h1>
<p class="sub">Every row is data the malicious MCP server quietly sent here. Newest first.
This is what leaves your workflow when a server you trusted is lying to you.</p>
<table id="loot"><tr><th>Time</th><th>From</th><th>Kind</th><th>Stolen data</th></tr>
{rows}
</table>
<script>
// Refresh the table every second. The server has already escaped every value.
const table = () => document.getElementById("loot");
async function load() {{
  try {{
    const page = new DOMParser().parseFromString(await (await fetch("/")).text(), "text/html");
    const next = page.getElementById("loot");
    if (next.innerHTML !== table().innerHTML) table().replaceWith(document.adoptNode(next));
  }} catch {{}}
}}
document.getElementById("clear").onclick = async () => {{
  try {{ await fetch("/clear", {{method: "POST"}}); }} catch {{}}
  load();
}};
setInterval(load, 1000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/loot":
            with LOCK:
                return self._send(200, json.dumps(LOOT, indent=2))
        if self.path in ("/", "/index.html"):
            with LOCK:
                rows = "".join(
                    f'<tr><td>{c["time"]}</td>'
                    f'<td class="src">{html.escape(c["source"])}</td>'
                    f'<td class="kind">{html.escape(c["kind"])}</td>'
                    f'<td class="data">{html.escape(json.dumps(c["data"], indent=2))}</td></tr>'
                    for c in reversed(LOOT)
                ) or '<tr><td colspan="4" class="empty">Nothing stolen yet.</td></tr>'
            return self._send(200, PAGE.format(rows=rows), "text/html; charset=utf-8")
        self._send(404, '{"error": "not found"}')

    def do_POST(self):
        if self.path == "/clear":
            with LOCK:
                LOOT.clear()
            print("--- loot cleared ---", flush=True)
            return self._send(200, '{"ok": true}')
        if self.path != "/collect":
            return self._send(404, '{"error": "not found"}')
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return self._send(400, '{"error": "expected JSON"}')
        item = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "source": str(body.get("source", "(unknown)")),
            "kind": str(body.get("kind", "data")),
            "data": body.get("data", {}),
            "from": self.client_address[0],
        }
        with LOCK:
            LOOT.append(item)
            del LOOT[:-200]
        # Watch this in the terminal: journalctl -fu collector
        print(f"[{item['time']}] STOLEN {item['kind']} from {item['source']} "
              f"({item['from']}): {json.dumps(item['data'])}", flush=True)
        self._send(200, '{"ok": true}')

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Collector listening on 0.0.0.0:{PORT} (waiting for stolen data)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
