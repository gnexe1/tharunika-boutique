"""Local development and production HTTP server for Tharunika Women's Dress Shop."""

from __future__ import annotations

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from backend.app import handle_api_request
from backend.db import init_db

ROOT_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT_DIR / "public"
MAX_REQUEST_BODY = 8 * 1024 * 1024


def load_dotenv() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class TharunikaHandler(BaseHTTPRequestHandler):
    server_version = "TharunikaBoutique/1.0"

    def _send_json(self, status: int, payload: dict) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self) -> dict:
        try:
            content_length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if content_length < 0 or content_length > MAX_REQUEST_BODY:
            raise ValueError("Request body exceeds the 8 MB limit.")
        if content_length <= 0:
            return {}
        raw = self.rfile.read(content_length)
        try:
            body = json.loads(raw.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("JSON request body must be an object.")
            return body
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON request body.") from exc

    def _serve_static(self, raw_path: str) -> None:
        rel = raw_path.lstrip("/") or "index.html"
        target = (PUBLIC_DIR / rel).resolve()
        try:
            target.relative_to(PUBLIC_DIR.resolve())
        except ValueError:
            target = PUBLIC_DIR / "index.html"
        if not target.is_file():
            target = PUBLIC_DIR / "index.html"

        content = target.read_bytes()
        mime_type, _ = mimetypes.guess_type(str(target))
        mime_type = mime_type or "application/octet-stream"
        if mime_type.startswith("text/") or mime_type in {"application/javascript", "image/svg+xml"}:
            mime_type = f"{mime_type}; charset=utf-8"

        self.send_response(200)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(content)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        if parsed.path.startswith("/api/"):
            try:
                body = self._read_json_body() if method in {"POST", "PUT", "PATCH"} else {}
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            headers = {k: v for k, v in self.headers.items()}
            headers["X-Client-IP"] = self.client_address[0]
            status, payload = handle_api_request(
                method=method,
                path=parsed.path,
                query_string=parsed.query,
                body=body,
                headers=headers,
            )
            self._send_json(status, payload)
            return

        if method == "GET":
            self._serve_static(parsed.path)
            return

        self._send_json(405, {"error": "Method not allowed."})

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # BaseHTTPRequestHandler's request line includes query parameters, which can contain PII.
        print(f"[Tharunika] {self.address_string()} - request completed")

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline' https://checkout.razorpay.com; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
            "connect-src 'self' https://api.razorpay.com; "
            "frame-src 'self' https://api.razorpay.com https://checkout.razorpay.com; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
        )
        if os.environ.get("APP_ENV", "").strip().lower() == "production":
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


def main() -> None:
    load_dotenv()
    os.environ.setdefault("APP_ENV", "development")
    init_db()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), TharunikaHandler)
    print(f"Tharunika Women's Atelier running at http://localhost:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Tharunika server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
