import http.server
import json
import os
import socketserver
from datetime import datetime, timezone

PORT = int(os.environ.get("PORT", "8000"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
INQUIRIES_FILE = os.path.join(BASE_DIR, "inquiries.jsonl")


class GreezHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def end_headers(self):
        if self.path.endswith((".css", ".js", ".svg")):
            self.send_header("Cache-Control", "public, max-age=3600")
        elif self.path.endswith(".json"):
            self.send_header("Cache-Control", "public, max-age=300")
        else:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_POST(self):
        if self.path != "/api/access":
            self.send_error(404, "Not Found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 4096)).decode("utf-8")
            payload = json.loads(raw or "{}")
            email = str(payload.get("email", "")).strip()
            if "@" not in email or "." not in email:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"invalid_email"}')
                return

            record = {
                "email": email,
                "ts": datetime.now(timezone.utc).isoformat(),
            }
            with open(INQUIRIES_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            print(f"[INQUIRY] {record['ts']} {email}", flush=True)

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        except Exception as exc:
            print(f"[INQUIRY_ERROR] {exc}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":false}')


if __name__ == "__main__":
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("0.0.0.0", PORT), GreezHandler) as httpd:
        print(f"Greez serving {WEB_DIR} on 0.0.0.0:{PORT}", flush=True)
        httpd.serve_forever()
