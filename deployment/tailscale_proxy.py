"""Serve SeekSpider to one Tailscale account from a loopback-only port."""
import http.client
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ASSETS = Path(__file__).with_name("assets")
STATIC = {
    "/manifest.webmanifest": "application/manifest+json",
    "/install-app.js": "text/javascript; charset=utf-8",
    "/install-app.css": "text/css; charset=utf-8",
    "/seekspider-192.png": "image/png",
    "/seekspider-512.png": "image/png",
}
MOBILE_LINKS = b"""\
  <link rel="manifest" href="/manifest.webmanifest">
  <link rel="stylesheet" href="/install-app.css">
  <script defer src="/install-app.js"></script>
  <link rel="icon" type="image/png" href="/seekspider-192.png">
  <link rel="apple-touch-icon" href="/seekspider-192.png">
  <meta name="theme-color" content="#0f1624">
"""
UPSTREAM_ORIGIN = "http://127.0.0.1:8765"


def make_handler(login, origin, upstream_host):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(15)
            super().setup()

        def log_message(self, *_):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            super().end_headers()

        def _forward(self):
            # Tailscale Serve strips untrusted identity headers. Bind the host port to loopback.
            accounts = self.headers.get_all("Tailscale-User-Login", [])
            if len(accounts) != 1 or accounts[0].casefold() != login:
                self.send_error(403)
                return
            target = urlsplit(self.path)
            if target.scheme or target.netloc or not self.path.startswith("/") or self.path.startswith("//"):
                self.send_error(400)
                return
            headers = {"Host": "127.0.0.1:8765"}
            body = None
            if self.command == "POST":
                if self.headers.get_all("Origin", []) != [origin] or self.headers.get_content_type() != "application/json":
                    self.send_error(403)
                    return
                lengths = self.headers.get_all("Content-Length", [])
                if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not lengths[0].isdigit():
                    self.send_error(400)
                    return
                try:
                    length = int(lengths[0])
                    if length > (8192 if target.path == "/api/keywords" else 4096):
                        self.send_error(413)
                        return
                    body = self.rfile.read(length)
                    if len(body) != length:
                        self.send_error(400)
                        return
                except (OSError, ValueError):
                    self.send_error(400)
                    return
                headers.update({"Origin": UPSTREAM_ORIGIN, "Content-Type": "application/json"})
            if self.command == "GET" and target.path in STATIC:
                payload = (ASSETS / target.path[1:]).read_bytes()
                status, content_type = 200, STATIC[target.path]
            else:
                upstream = http.client.HTTPConnection(upstream_host, 8765, timeout=40)
                try:
                    upstream.request(self.command, self.path, body, headers)
                    response = upstream.getresponse()
                    status, content_type = response.status, response.getheader("Content-Type")
                    payload = response.read()
                except (OSError, http.client.HTTPException):
                    self.send_error(502, "SeekSpider indisponible")
                    return
                finally:
                    upstream.close()
                if status == 200 and target.path == "/" and content_type and content_type.startswith("text/html"):
                    payload = payload.replace(b"</head>", MOBILE_LINKS + b"</head>", 1)
            self.send_response(status)
            if content_type:
                self.send_header("Content-Type", content_type)
            if status != 204:
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if payload:
                self.wfile.write(payload)

        do_GET = _forward
        do_POST = _forward

    return Handler


if __name__ == "__main__":
    login = os.environ["SEEKSPIDER_TAILSCALE_USER"].strip().casefold()
    origin = os.environ["SEEKSPIDER_ORIGIN"].strip()
    url = urlsplit(origin)
    if not login or url.scheme != "https" or not url.netloc or url.username or url.path or url.query or url.fragment:
        raise SystemExit("Set the approved Tailscale login and an exact HTTPS origin.")
    # The Docker port mapping binds this to 127.0.0.1 on the host.
    server = ThreadingHTTPServer(("0.0.0.0", 8766), make_handler(login, origin, "seekspider-ui"))
    server.serve_forever()
