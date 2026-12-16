import http.server
import json
import os
import smtplib
import sqlite3
import threading
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import urlsplit

PORT = int(os.environ.get("PORT", "8000"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
DATA_DIR = os.environ.get("DATA_DIR", "/data" if os.path.isdir("/data") else BASE_DIR)
DB_PATH = os.path.join(DATA_DIR, "greez.db")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")

NOTIFY_TO = os.environ.get("NOTIFY_TO", "contact@greez.eu")
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
RESEND_FROM = os.environ.get("RESEND_FROM", "Greez Alerts <onboarding@resend.dev>")
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()

CLEAN_ROUTES = {
    "/post-subsidy": "/post-subsidy.html",
    "/ppa-calculator": "/ppa-calculator.html",
    "/curtailment-audit": "/curtailment-audit.html",
    "/bess-siting": "/bess-siting.html",
}


def init_db() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS inquiries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                use_case TEXT DEFAULT 'general',
                note TEXT DEFAULT '',
                ip TEXT,
                user_agent TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        for col_sql in (
            "ALTER TABLE inquiries ADD COLUMN use_case TEXT DEFAULT 'general'",
            "ALTER TABLE inquiries ADD COLUMN note TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
            except sqlite3.OperationalError:
                pass
        conn.commit()
    print(f"Greez SQLite DB ready at {DB_PATH}", flush=True)


def _send_notification(row_id: int, email: str, use_case: str, note: str, ts: str) -> None:
    subject = f"[Greez] New inquiry #{row_id} ({use_case}): {email}"
    text_body = (
        f"New inquiry submitted on greez.eu\n\n"
        f"ID:       #{row_id}\n"
        f"Email:    {email}\n"
        f"Use case: {use_case}\n"
        f"Note:     {note or '—'}\n"
        f"Time UTC: {ts}\n"
    )

    if RESEND_API_KEY:
        try:
            payload = json.dumps(
                {
                    "from": RESEND_FROM,
                    "to": [NOTIFY_TO],
                    "reply_to": email,
                    "subject": subject,
                    "text": text_body,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=payload,
                headers={
                    "Authorization": f"Bearer {RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                print(f"[NOTIFY_RESEND] #{row_id} -> {NOTIFY_TO} HTTP {resp.status}", flush=True)
            return
        except Exception as exc:
            print(f"[NOTIFY_RESEND_ERROR] #{row_id}: {exc}", flush=True)

    if SMTP_USER and SMTP_PASS:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = SMTP_USER
            msg["To"] = NOTIFY_TO
            msg["Reply-To"] = email
            msg.set_content(text_body)
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12) as srv:
                srv.starttls()
                srv.login(SMTP_USER, SMTP_PASS)
                srv.send_message(msg)
            print(f"[NOTIFY_SMTP] #{row_id} -> {NOTIFY_TO} sent", flush=True)
            return
        except Exception as exc:
            print(f"[NOTIFY_SMTP_ERROR] #{row_id}: {exc}", flush=True)

    print(f"[NOTIFY_SKIP] #{row_id}: set RESEND_API_KEY or SMTP_USER/SMTP_PASS to email {NOTIFY_TO}", flush=True)


def save_inquiry(email: str, use_case: str, note: str, ip: str, user_agent: str) -> int:
    ts = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO inquiries (email, use_case, note, ip, user_agent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (email, use_case, note, ip, user_agent, ts),
        )
        conn.commit()
        row_id = int(cur.lastrowid or 0)
    print(f"[INQUIRY #{row_id}] {ts} [{use_case}] {email} {note}", flush=True)
    threading.Thread(
        target=_send_notification,
        args=(row_id, email, use_case, note, ts),
        daemon=True,
    ).start()
    return row_id


def list_inquiries(limit: int = 200) -> list[dict]:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, email, use_case, note, ip, user_agent, created_at FROM inquiries ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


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

    def do_GET(self):
        parsed = urlsplit(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path == "/api/inquiries":
            auth = self.headers.get("Authorization", "")
            if not ADMIN_TOKEN or auth != f"Bearer {ADMIN_TOKEN}":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"unauthorized"}')
                return
            rows = list_inquiries()
            body = json.dumps({"ok": True, "count": len(rows), "inquiries": rows}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return

        if clean_path == "/sitemap.xml":
            sitemap_path = os.path.join(WEB_DIR, "sitemap.xml")
            if os.path.isfile(sitemap_path):
                data = open(sitemap_path, "rb").read()
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=300")
                self.end_headers()
                self.wfile.write(data)
                return

        if clean_path in CLEAN_ROUTES:
            self.path = CLEAN_ROUTES[clean_path] + (f"?{parsed.query}" if parsed.query else "")

        super().do_GET()

    def do_POST(self):
        if self.path != "/api/access":
            self.send_error(404, "Not Found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 4096)).decode("utf-8")
            payload = json.loads(raw or "{}")
            email = str(payload.get("email", "")).strip()
            use_case = str(payload.get("use_case", "general")).strip()[:64] or "general"
            note = str(payload.get("note", "")).strip()[:300]

            if "@" not in email or "." not in email:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"invalid_email"}')
                return

            ip = (self.headers.get("X-Forwarded-For") or self.client_address[0] or "").split(",")[0].strip()
            ua = (self.headers.get("User-Agent") or "")[:200]
            row_id = save_inquiry(email, use_case, note, ip, ua)

            body = json.dumps({"ok": True, "id": row_id}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        except Exception as exc:
            print(f"[INQUIRY_ERROR] {exc}", flush=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":false}')


if __name__ == "__main__":
    init_db()
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    with http.server.ThreadingHTTPServer(("0.0.0.0", PORT), GreezHandler) as httpd:
        print(f"Greez serving {WEB_DIR} on 0.0.0.0:{PORT} (threaded)", flush=True)
        httpd.serve_forever()
