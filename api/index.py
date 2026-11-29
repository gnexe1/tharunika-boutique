"""Vercel Python Serverless Function entry point for /api/* routes."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from backend.app import handle_api_request
from backend.db import validate_production_config

MAX_REQUEST_BODY = 8 * 1024 * 1024
validate_production_config()


class handler(BaseHTTPRequestHandler):  # noqa: N801
    def _send_json(self, status: int, payload: dict) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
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
        self.end_headers()
        self.wfile.write(encoded)

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        body = {}
        if method in {"POST", "PUT", "PATCH"}:
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length header."})
                return
            if length < 0 or length > MAX_REQUEST_BODY:
                self._send_json(413, {"error": "Request body exceeds the 8 MB limit."})
                return
            if length > 0:
                raw = self.rfile.read(length)
                try:
                    body = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON body."})
                    return
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "JSON request body must be an object."})
                    return

        headers = {k: v for k, v in self.headers.items()}
        forwarded_for = self.headers.get("x-vercel-forwarded-for", self.headers.get("x-forwarded-for", ""))
        headers["X-Client-IP"] = forwarded_for.split(",", 1)[0].strip()[:64] or "unknown"
        status, payload = handle_api_request(
            method=method,
            path=parsed.path,
            query_string=parsed.query,
            body=body,
            headers=headers,
        )
        self._send_json(status, payload)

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
