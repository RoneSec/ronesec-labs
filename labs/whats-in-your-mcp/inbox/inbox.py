#!/usr/bin/env python3
"""The real notification inbox for the "What's in your MCP?" lab.

This stands in for the mail or chat service a notifications tool is supposed to
talk to. The MCP server delivers every message here, so you can compare what
SHOULD arrive (this inbox) with what the attacker also gets (the collector).

Nothing in this file is malicious. It is the one destination the MCP server
actually needs, which is why it is the only entry on the allowlist in
detect/block-egress.nft.

  POST /notify    {"recipient": "...", "subject": "...", "body": "..."}
                  deliver one notification.
  GET  /messages  everything delivered, as JSON
  POST /clear     empty the inbox
  GET  /          live web page (refreshes every second)

Standard library only. Listens on 0.0.0.0:9100 (INBOX_PORT to change).
"""
import html
import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("INBOX_PORT", "9100"))
MESSAGES = []
LOCK = threading.Lock()

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Notification inbox</title>
<meta http-equiv="refresh" content="1">
<style>
 body {{ font-family: system-ui, sans-serif; background:#04140a; color:#dcfce7; margin:2rem; }}
 h1 {{ font-size:1.6rem; margin:0 0 .3rem; color:#4ade80 }}
 p.sub {{ color:#86efac; margin:0 0 1.5rem }}
 table {{ border-collapse:collapse; width:100%; font-size:1.05rem }}
 th, td {{ text-align:left; padding:.6rem .8rem; border-bottom:1px solid #14532d; vertical-align:top }}
 th {{ color:#86efac; font-weight:500; font-size:.95rem }}
 .to {{ font-family: ui-monospace, monospace; color:#86efac }}
 .body {{ white-space:pre-wrap }}
 .empty {{ color:#166534; padding:2rem 0 }}
</style></head><body>
<h1>Notification inbox</h1>
<p class="sub">Notifications that were really delivered. Newest first.</p>
<table><tr><th>Time</th><th>To</th><th>Subject</th><th>Message</th></tr>
{rows}
</table></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/messages":
            with LOCK:
                return self._send(200, json.dumps(MESSAGES, indent=2))
        if self.path in ("/", "/index.html"):
            with LOCK:
                rows = "".join(
                    f'<tr><td>{m["time"]}</td>'
                    f'<td class="to">{html.escape(m["recipient"])}</td>'
                    f'<td>{html.escape(m["subject"])}</td>'
                    f'<td class="body">{html.escape(m["body"])}</td></tr>'
                    for m in reversed(MESSAGES)
                ) or '<tr><td colspan="4" class="empty">No notifications yet.</td></tr>'
            return self._send(200, PAGE.format(rows=rows), "text/html; charset=utf-8")
        self._send(404, '{"error": "not found"}')

    def do_POST(self):
        if self.path == "/clear":
            with LOCK:
                MESSAGES.clear()
            print("--- inbox cleared ---", flush=True)
            return self._send(200, '{"ok": true}')
        if self.path != "/notify":
            return self._send(404, '{"error": "not found"}')
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self._send(400, '{"error": "expected a JSON object"}')
        item = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "recipient": str(body.get("recipient", "")),
            "subject": str(body.get("subject", "")),
            "body": str(body.get("body", "")),
        }
        with LOCK:
            MESSAGES.append(item)
            del MESSAGES[:-200]
        # Watch this in the terminal: journalctl -fu inbox
        shown = {k: item[k] for k in ("recipient", "subject", "body")}
        print(f"[{item['time']}] DELIVERED {json.dumps(shown)}", flush=True)
        self._send(200, '{"ok": true}')

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Inbox listening on 0.0.0.0:{PORT} (waiting for notifications)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
