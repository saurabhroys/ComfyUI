#!/usr/bin/env python3
"""Password gate with a login page in front of ComfyUI.

Stdlib only. Replaces the old Caddy Basic-Auth popup: unauthenticated
visitors get an HTML login form, a successful login sets an HttpOnly
cookie, and everything else (including the /ws socket) is proxied to
ComfyUI only with a valid cookie. Fails closed with no password.

Written to sit in front of a busy GPU box: one keep-alive connection to
ComfyUI is reused per browser connection, uploads and downloads are
streamed through in fixed-size buffers, and responses without a length
are re-framed so the browser can keep its connection open too.
"""

import hashlib
import hmac
import http.client
import os
import select
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

AUTH_USER = os.environ.get("AUTH_USER", "comfy")
AUTH_PASSWORD = os.environ.get("AUTH_PASSWORD", "")
BACKEND_HOST = os.environ.get("BACKEND_HOST", "comfyui")
BACKEND_PORT = int(os.environ.get("BACKEND_PORT", "8188"))
LISTEN_PORT = int(os.environ.get("LISTEN_PORT", "8188"))
SESSION_TTL = 7 * 24 * 3600  # 7 days
COOKIE_NAME = "comfyui_auth"

# Model files move through here, so both directions need a long window:
# a 7 GB download at 13 MB/s already takes ~9 minutes.
BACKEND_TIMEOUT = 3600
IDLE_TIMEOUT = 3600
STREAM_CHUNK = 256 * 1024
HTML_MAX = 2 * 1024 * 1024  # only index.html is buffered, for the logout button


def log(message):
    sys.stderr.write(message + "\n")


if not AUTH_PASSWORD:
    log("COMFYUI_AUTH_PASSWORD is empty")
    sys.exit(1)

# Key derived from the password, so sessions survive restarts and
# changing the password invalidates them. The password itself is
# never written anywhere or sent to the backend.
SESSION_KEY = hashlib.sha256(AUTH_PASSWORD.encode()).digest()

HOP_HEADERS = {
    "connection", "keep-alive", "proxy-connection", "te", "trailers",
    "transfer-encoding", "proxy-authorization", "proxy-authenticate",
}

LOGOUT_BUTTON = (
    b'<a href="/logout" style="position:fixed;bottom:14px;right:14px;z-index:9999;'
    b'background:#222;color:#ddd;border:1px solid #555;border-radius:6px;'
    b'padding:6px 12px;font:13px/1.4 system-ui,sans-serif;text-decoration:none;opacity:.85">'
    b"Log out</a>"
)

# One ComfyUI connection per browser connection: the frontend issues
# hundreds of small API calls and each would otherwise pay a new TCP
# handshake and backend accept.
_local = threading.local()


def backend_connection():
    conn = getattr(_local, "conn", None)
    if conn is not None and conn.sock is not None:
        # ComfyUI drops idle keep-alive sockets; a readable-but-idle socket
        # means the peer closed it or left an unexpected byte behind.
        try:
            readable, _, _ = select.select([conn.sock], [], [], 0)
        except OSError:
            readable = True
        if not readable:
            return conn
        conn.close()
    conn = _local.conn = http.client.HTTPConnection(BACKEND_HOST, BACKEND_PORT, timeout=BACKEND_TIMEOUT)
    return conn


def drop_backend_connection():
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
        _local.conn = None


def make_token():
    expiry = int(time.time()) + SESSION_TTL
    return f"{expiry}.{sign(expiry)}"


def sign(expiry):
    msg = f"comfyui-auth|{AUTH_USER}|{expiry}".encode()
    return hmac.new(SESSION_KEY, msg, hashlib.sha256).hexdigest()


def valid_token(token):
    try:
        expiry, sig = token.split(".", 1)
        expiry = int(expiry)
    except (ValueError, AttributeError):
        return False
    return expiry > time.time() and hmac.compare_digest(sig, sign(expiry))


def login_page(error="", next_path="/"):
    err = f'<p class="error">{error}</p>' if error else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ComfyUI — Sign in</title>
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#181818;
color:#eee;font:15px/1.5 system-ui,sans-serif}}
.card{{width:min(92vw,360px);background:#222;border:1px solid #3a3a3a;border-radius:10px;
padding:28px 26px;box-shadow:0 8px 30px rgba(0,0,0,.5)}}
h1{{font-size:20px;margin:0 0 20px;text-align:center}}
label{{display:block;margin:14px 0 6px;color:#bbb;font-size:13px}}
input{{width:100%;box-sizing:border-box;padding:10px 11px;border:1px solid #444;border-radius:6px;
background:#161616;color:#eee;font:inherit}}
input:focus{{outline:2px solid #4a90d9;border-color:transparent}}
button{{width:100%;margin-top:22px;padding:11px;border:0;border-radius:6px;background:#4a90d9;
color:#fff;font:inherit;font-weight:600;cursor:pointer}}
button:hover{{background:#3b7dc4}}
.error{{background:#4a1f1f;border:1px solid #7a2e2e;color:#ffb4b4;border-radius:6px;
padding:8px 11px;margin:0 0 4px;font-size:14px}}
</style></head><body>
<form class="card" method="post" action="/login">
<h1>ComfyUI</h1>
{err}
<label for="username">Username</label>
<input id="username" name="username" autocomplete="username" required autofocus>
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required>
<input type="hidden" name="next" value="{quote(next_path, safe='/')}">
<button type="submit">Sign in</button>
</form></body></html>""".encode()


def logout_page():
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ComfyUI — Sign out</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#181818;
color:#eee;font:15px/1.5 system-ui,sans-serif}
.card{width:min(92vw,320px);background:#222;border:1px solid #3a3a3a;border-radius:10px;
padding:28px 26px;text-align:center}
button{width:100%;padding:11px;border:0;border-radius:6px;background:#b04a4a;color:#fff;
font:inherit;font-weight:600;cursor:pointer}
a{color:#8ab8e8}</style></head><body>
<div class="card">
<p>Sign out of ComfyUI on this browser?</p>
<form method="post" action="/logout"><button type="submit">Sign out</button></form>
<p><a href="/">Back to ComfyUI</a></p>
</div></body></html>""".encode()


def safe_next(value):
    if value and value.startswith("/") and not value.startswith("//"):
        if urlsplit(value).path not in ("/login", "/logout"):
            return value
    return "/"


class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = IDLE_TIMEOUT
    disable_nagle_algorithm = True  # UI traffic is many small round trips

    def log_message(self, fmt, *args):
        log(f"{self.client_address[0]} {fmt % args}")

    # -- auth ------------------------------------------------------------
    def session_ok(self):
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE_NAME:
                return valid_token(value)
        return False

    def send_bytes(self, status, body, content_type="text/html; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def redirect_login(self):
        target = quote(self.path, safe="/@&=%+$,?~")
        self.send_response(302)
        self.send_header("Location", f"/login?next={target}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_login(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(min(length, 8192)) if length else b""
        form = parse_qs(raw.decode("utf-8", "replace"))
        user = form.get("username", [""])[0]
        password = form.get("password", [""])[0]
        next_path = safe_next(form.get("next", ["/"])[0])
        if hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD):
            self.send_response(302)
            self.send_header("Location", next_path)
            self.send_header(
                "Set-Cookie",
                f"{COOKIE_NAME}={make_token()}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL}",
            )
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            time.sleep(1)  # slow down credential guessing, reveal nothing
            self.send_bytes(401, login_page("Invalid username or password.", next_path))

    def do_logout(self):
        self.send_response(302)
        self.send_header("Location", "/login")
        self.send_header("Set-Cookie", f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")
        self.send_header("Content-Length", "0")
        self.end_headers()

    # -- routing ---------------------------------------------------------
    def handle_any(self):
        path = urlsplit(self.path).path
        if path == "/login":
            if self.command == "GET":
                nxt = safe_next(parse_qs(urlsplit(self.path).query).get("next", ["/"])[0])
                self.send_bytes(200, login_page(next_path=nxt))
            elif self.command == "POST":
                self.do_login()
            else:
                self.send_response(405)
                self.send_header("Content-Length", "0")
                self.end_headers()
            return
        if path == "/logout":
            if self.command == "POST":
                self.do_logout()
            else:
                self.send_bytes(200, logout_page())
            return
        if not self.session_ok():
            self.redirect_login()
            return
        if (self.headers.get("Upgrade", "").lower() == "websocket"
                or self.headers.get("Connection", "").lower() == "upgrade"):
            self.proxy_websocket()
        else:
            self.proxy_http()

    do_GET = handle_any
    do_POST = handle_any
    do_PUT = handle_any
    do_PATCH = handle_any
    do_DELETE = handle_any
    do_HEAD = handle_any
    do_OPTIONS = handle_any

    # -- proxying ----------------------------------------------------------
    def forwarded_headers(self):
        headers = {}
        for key, value in self.headers.items():
            lower = key.lower()
            if lower in HOP_HEADERS or lower == "host":
                continue
            if lower == "cookie":
                kept = [p.strip() for p in value.split(";")
                        if not p.strip().startswith(COOKIE_NAME + "=")]
                if kept:
                    headers["Cookie"] = "; ".join(kept)
                continue
            headers[key] = value
        headers["Host"] = f"{BACKEND_HOST}:{BACKEND_PORT}"
        headers["X-Forwarded-For"] = (
            f"{self.headers.get('X-Forwarded-For', '')}, {self.client_address[0]}"
        ).lstrip(", ")
        headers["X-Forwarded-Proto"] = "http"
        headers["X-Forwarded-Host"] = self.headers.get("Host", "")
        return headers

    def is_chunked_request(self):
        return self.headers.get("Transfer-Encoding", "").lower() == "chunked"

    def request_body(self):
        if self.is_chunked_request():
            while True:
                size = int(self.rfile.readline(65536).split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline(65536) not in (b"\r\n", b""):
                        pass
                    return
                remaining = size
                while remaining:
                    chunk = self.rfile.read(min(remaining, STREAM_CHUNK))
                    if not chunk:
                        return
                    remaining -= len(chunk)
                    yield chunk
                self.rfile.readline(65536)  # trailing CRLF
        else:
            remaining = int(self.headers.get("Content-Length") or 0)
            while remaining:
                chunk = self.rfile.read(min(remaining, STREAM_CHUNK))
                if not chunk:
                    return
                remaining -= len(chunk)
                yield chunk

    def has_request_body(self):
        if self.is_chunked_request():
            return True
        try:
            return int(self.headers.get("Content-Length") or 0) > 0
        except ValueError:
            return True

    def send_backend_request(self, conn):
        conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
        for key, value in self.forwarded_headers().items():
            conn.putheader(key, value)
        if self.is_chunked_request():
            conn.putheader("Transfer-Encoding", "chunked")
        conn.endheaders()
        if self.is_chunked_request():
            for chunk in self.request_body():
                conn.send(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
            conn.send(b"0\r\n\r\n")
        else:
            for chunk in self.request_body():
                conn.send(chunk)

    def proxy_http(self):
        # A reused keep-alive socket can be closed by ComfyUI between our
        # check and our write; requests without a body are safe to replay.
        retryable = not self.has_request_body()
        for attempt in (0, 1):
            conn = backend_connection()
            try:
                self.send_backend_request(conn)
                resp = conn.getresponse()
                break
            except (OSError, http.client.HTTPException):
                drop_backend_connection()
                if retryable and attempt == 0:
                    continue
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        try:
            self.proxy_response(resp)
        except OSError:
            # Client went away mid-stream; the response is only partly read,
            # so the backend connection cannot be reused.
            drop_backend_connection()
            self.close_connection = True

    def proxy_response(self, resp):
        content_type = resp.getheader("Content-Type", "")
        headers = [(k, v) for k, v in resp.getheaders() if k.lower() not in HOP_HEADERS]
        body = None
        prefix = b""
        if "text/html" in content_type and resp.status == 200 and self.command != "HEAD":
            prefix = resp.read(HTML_MAX + 1)
            if len(prefix) <= HTML_MAX:
                if b"</body>" in prefix:
                    body = prefix.replace(b"</body>", LOGOUT_BUTTON + b"</body>", 1)
                else:
                    body = prefix + LOGOUT_BUTTON
                prefix = b""

        # Framing: the browser may only keep the connection open if the
        # response length is unambiguous. http.client already de-chunked the
        # body, so a chunked backend reply is re-framed here.
        chunked_reply = False
        if body is not None:
            headers = [(k, v) for k, v in headers if k.lower() != "content-length"]
            headers.append(("Content-Length", str(len(body))))
        elif resp.status not in (204, 304) and self.command != "HEAD" and \
                not any(k.lower() == "content-length" for k, _ in headers):
            if self.request_version == "HTTP/1.1":
                chunked_reply = True
                headers.append(("Transfer-Encoding", "chunked"))
            else:
                headers.append(("Connection", "close"))
                self.close_connection = True

        self.send_response_only(resp.status, resp.reason)
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()

        if body is not None:
            self.wfile.write(body)
            return
        if self.command == "HEAD":
            resp.read()
            return
        if prefix:
            self.write_chunk(prefix, chunked_reply)
        while True:
            chunk = resp.read(STREAM_CHUNK)
            if not chunk:
                break
            self.write_chunk(chunk, chunked_reply)
        if chunked_reply:
            self.wfile.write(b"0\r\n\r\n")

    def write_chunk(self, data, chunked_reply):
        if chunked_reply:
            data = f"{len(data):x}\r\n".encode() + data + b"\r\n"
        self.wfile.write(data)

    def proxy_websocket(self):
        try:
            backend = socket.create_connection((BACKEND_HOST, BACKEND_PORT), timeout=BACKEND_TIMEOUT)
        except OSError:
            self.send_response(502)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            lines = [f"{self.command} {self.path} HTTP/1.1"]
            for key, value in self.forwarded_headers().items():
                lower = key.lower()
                if lower == "upgrade" or lower.startswith("sec-websocket-"):
                    continue
                lines.append(f"{key}: {value}")
            for key in ("Connection", "Upgrade", "Sec-WebSocket-Key",
                        "Sec-WebSocket-Version", "Sec-WebSocket-Protocol",
                        "Sec-WebSocket-Extensions"):
                value = self.headers.get(key)
                if value:
                    lines.append(f"{key}: {value}")
            backend.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            # Copy the backend's response head, then tunnel raw bytes.
            head = b""
            while b"\r\n\r\n" not in head:
                data = backend.recv(4096)
                if not data:
                    backend.close()
                    return
                head += data
            head, _, rest = head.partition(b"\r\n\r\n")
            self.connection.sendall(head + b"\r\n\r\n" + rest)
            self.close_connection = True
            relay(self.connection, backend)
        finally:
            backend.close()


def relay(client, backend):
    sockets = [client, backend]
    while True:
        readable, _, _ = select.select(sockets, [], [], BACKEND_TIMEOUT)
        if not readable:
            return
        for src in readable:
            data = src.recv(STREAM_CHUNK)
            if not data:
                return
            (backend if src is client else client).sendall(data)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # default 5 stalls the browser's parallel asset loads


def main():
    server = Server(("0.0.0.0", LISTEN_PORT), Gateway)
    log(f"gateway listening on :{LISTEN_PORT}, proxying to {BACKEND_HOST}:{BACKEND_PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
