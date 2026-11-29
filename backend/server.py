"""
python server.py            # http://localhost:8000
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import route_intent

FRONTEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
TYPES = {".html": "text/html", ".css": "text/css", ".js": "application/javascript"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        name = "index.html" if self.path in ("/", "") else os.path.basename(self.path.split("?")[0])
        path = os.path.join(FRONTEND, name)
        if not os.path.isfile(path):
            return self._send(404, b'{"error":"not found"}')
        with open(path, "rb") as f:
            self._send(200, f.read(), TYPES.get(os.path.splitext(name)[1], "text/plain"))

    def do_POST(self):
        if self.path != "/api/route":
            return self._send(404, b'{"error":"not found"}')
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            query = str(body.get("query", "")).strip()
            if not query:
                return self._send(400, b'{"error":"query is required"}')
            result = route_intent.route_intent(query, offline=bool(body.get("offline")))
            self._send(200, json.dumps({"result": result, "meta": route_intent.last_meta}).encode())
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}).encode())

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    try:  # warm-up: import SDK + TLS handshake, so the first request isn't slow
        route_intent.client().models.retrieve(route_intent.config.MODEL)
    except Exception:
        pass
    print(f"Open http://localhost:{port}")
    ThreadingHTTPServer(("", port), Handler).serve_forever()
