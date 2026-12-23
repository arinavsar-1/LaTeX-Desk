"""The local web server behind the LaTeX Desk window.

The page can read files and run commands, so the server has to be sure that a
request comes from the page and not from another website or another user:

* It listens on 127.0.0.1 only.
* Every operation needs a secret token in a custom header. Another website
  can't send that header, because the browser asks this server first and it
  never agrees.
* The Host header must name this server, which stops DNS rebinding, and an
  Origin header, when there is one, must be this server's own.
* The page gets the token by trading in a launch code that works once.
* A Content-Security-Policy stops the page from running any script that isn't
  part of LaTeX Desk, including scripts hidden in a PDF, and from being framed.
"""

import base64
import errno
import hashlib
import hmac
import json
import re
import secrets
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai, claude, files, openai, tex

HOST = "127.0.0.1"
OPERATIONS = {**files.OPERATIONS, **ai.OPERATIONS, **claude.OPERATIONS, **openai.OPERATIONS, **tex.OPERATIONS}
WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MAX_BODY = 512 * 1024 * 1024
CODE_LIFE = 300  # seconds


def load_pages(web=WEB):
    """Read the page's files once. Nothing else is ever served."""
    pages = {}
    for f in web.rglob("*"):
        if f.is_file() and f.suffix in TYPES:
            pages["/" + f.relative_to(web).as_posix()] = (TYPES[f.suffix] + "; charset=utf-8", f.read_bytes())
    pages["/"] = pages["/index.html"]
    return pages


def content_policy(html):
    """Allow the page's own files and the exact inline scripts it ships with."""
    inline = re.findall(rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", html, re.S)
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s).digest()).decode() + "'" for s in inline)
    return (
        "default-src 'none'; script-src 'self' " + hashes + "; worker-src 'self'; connect-src 'self'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


class DeskServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port):
        self.pages = load_pages()
        self.policy = content_policy(self.pages["/"][1])
        self.token = secrets.token_urlsafe(32)
        self.launch_secret = secrets.token_urlsafe(32)
        self._codes = {}
        self._lock = threading.Lock()
        super().__init__((HOST, port), Handler)
        self.address = "%s:%d" % (HOST, self.server_address[1])
        self.origin = "http://" + self.address

    def server_bind(self):
        # HTTPServer also looks up this computer's network name here. We don't need it,
        # and on a Mac it is slow and asks for permission to find devices on the network.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        pass  # the window closed in the middle of a request

    def new_code(self):
        code = secrets.token_urlsafe(32)
        with self._lock:
            self._codes[code] = time.monotonic() + CODE_LIFE
        return code

    def use_code(self, code):
        with self._lock:
            return self._codes.pop(code, 0) > time.monotonic()

    def launch_url(self):
        # After "#", so it is never sent over the network or logged.
        return self.origin + "/#launch=" + self.new_code()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LaTeXDesk"
    sys_version = ""
    timeout = 600

    def log_message(self, *args):
        pass

    def _send(self, status, kind, body):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Content-Security-Policy", self.server.policy)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, value):
        self._send(status, "application/json", json.dumps(value).encode())

    def _refuse(self, status, why):
        self.close_connection = True  # the body, if any, was not read
        self._json(status, {"error": why})

    def _is_local(self):
        origin = self.headers.get("Origin")
        return self.headers.get("Host") == self.server.address and origin in (None, self.server.origin)

    def _has(self, header, secret):
        return hmac.compare_digest((self.headers.get(header) or "").encode(), secret.encode())

    def do_GET(self):
        if not self._is_local():
            return self._refuse(403, "EPERM: not allowed")
        page = self.server.pages.get(self.path.split("?")[0])
        if not page:
            return self._refuse(404, "ENOENT: no such page")
        self._send(200, *page)

    def do_POST(self):
        if not self._is_local():
            return self._refuse(403, "EPERM: not allowed")
        name = self.path[len("/api/"):] if self.path.startswith("/api/") else ""
        # Without the token, only these two do anything, and each needs a secret of its own.
        if name == "session":
            if not self.server.use_code(self.headers.get("X-Launch-Code") or ""):
                return self._refuse(403, "EPERM: this link has been used or is too old")
            return self._json(200, {"token": self.server.token})
        if name == "launch":
            if not self._has("X-Launch-Secret", self.server.launch_secret):
                return self._refuse(403, "EPERM: not allowed")
            return self._json(200, {"url": self.server.launch_url()})
        if not self._has("X-Desk-Token", self.server.token):
            return self._refuse(403, "EPERM: not allowed")
        operation = OPERATIONS.get(name)
        if not operation:
            return self._refuse(404, "ENOSYS: no such operation")
        try:
            size = int(self.headers.get("Content-Length") or "")
        except ValueError:
            return self._refuse(411, "EINVAL: a length is needed")
        if not 0 <= size <= MAX_BODY:
            return self._refuse(413, "EFBIG: too large")
        raw = self.rfile.read(size)
        try:
            args = json.loads(raw)
            result = operation(**args)
        except OSError as e:
            code = errno.errorcode.get(e.errno, "EIO") if e.errno else "EIO"
            where = " '%s'" % e.filename if e.filename else ""
            return self._json(400, {"error": "%s: %s%s" % (code, e.strerror or e, where)})
        except Exception as e:
            return self._json(400, {"error": "EINVAL: %s" % e})
        if isinstance(result, bytes):
            return self._send(200, "application/octet-stream", result)
        self._json(200, {"value": result})
