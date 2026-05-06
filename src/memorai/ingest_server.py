"""Minimal HTTP server that receives POST /ingest from the Firefox extension."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer

from loguru import logger


class _Handler(BaseHTTPRequestHandler):
    callback: Callable[[str, str], None]

    def do_POST(self) -> None:
        if self.path != "/ingest":
            self.send_response(404)
            self.end_headers()
            return
        content_length = int(self.headers["Content-Length"])
        request_body = self.rfile.read(content_length)
        data = json.loads(request_body)
        url = data.get("url")
        browser: str = data.get("browser", "Firefox")
        if url is None:
            self.send_response(400, "No URL found ")
            self.end_headers()
            return
        logger.info("Ingest request received: {url}", url=url)
        self.callback(url, browser)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "ok"}')

    def log_message(self, _format: str, *_args: object) -> None:
        pass  # suppress default request logging


class IngestServer:
    def __init__(
        self, callback: Callable[[str, str], None], host: str = "127.0.0.1", port: int = 8765
    ) -> None:
        self._callback = callback
        self._host = host
        self._port = port
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        handler = _Handler
        handler.callback = self._callback
        self._server = HTTPServer((self._host, self._port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        logger.info("Ingest server listening on {host}:{port}", host=self._host, port=self._port)

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
        if self._thread:
            self._thread.join()
