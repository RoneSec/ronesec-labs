#!/usr/bin/env python3
"""The team's notification inbox for the RoneSec labs.

The notifications MCP server delivers each message here. This is the place the
message is supposed to reach, unlike the attacker's collector (10.20.0.40).

  GET  /          the inbox as a web page (page.html)
  POST /notify    {"recipient": "...", "subject": "...", "body": "..."}
  GET  /messages  everything delivered, as JSON (last 200, memory only)
  POST /clear     empty the inbox

Standard library only. Listens on 0.0.0.0:9100 (INBOX_PORT to change).
"""
import json
import os
import threading
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("INBOX_PORT", "9100"))
MAX_BODY = 64 * 1024
PAGE = Path(__file__).with_name("page.html").read_bytes()
MESSAGES = []
LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def _send(self, code, value):
        data = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(PAGE)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            return self.wfile.write(PAGE)
        if self.path != "/messages":
            return self._send(404, {"error": "not found"})
        with LOCK:
            items = list(MESSAGES)
        self._send(200, items)

    def do_POST(self):
        if self.path == "/clear":
            with LOCK:
                MESSAGES.clear()
            return self._send(200, {"ok": True})
        if self.path != "/notify":
            return self._send(404, {"error": "not found"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_BODY:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            message = {k: str(body[k]) for k in ("recipient", "subject", "body")}
        except (ValueError, KeyError, TypeError):
            return self._send(400, {"error": "expected JSON with recipient, subject and body"})
        now = datetime.now().strftime("%H:%M:%S")
        with LOCK:
            MESSAGES.append({"id": uuid.uuid4().hex, "time": now, **message})
            del MESSAGES[:-200]
        # Watch this in the terminal: journalctl -fu inbox
        print(f"[{now}] DELIVERED {json.dumps(message)}", flush=True)
        self._send(200, {"ok": True})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
