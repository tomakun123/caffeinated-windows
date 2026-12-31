"""
Phone remote: a tiny web server for the home network that serves one page of
buttons (phonepage.py) and passes its taps to the app.

Access is by secret link: every address starts with a random 128-bit token that
only the QR code reveals. Anything else gets a bare 404, and devices outside the
local network are dropped. Traffic is plain HTTP, so it suits trusted networks.
"""
from __future__ import annotations
import hmac
import io
import ipaddress
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from typing import Callable, Optional

from logo import make_logo
from phonepage import PAGE

PORT     = 47321            # fixed, so a page saved on the phone keeps working
MAX_BODY = 1024


def new_token() -> str:
    return secrets.token_urlsafe(16)


def lan_address() -> Optional[str]:
    """This PC's address on the network it uses, or None when offline."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))             # picks a route; UDP connect sends nothing
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith(("127.", "0.")) else ip


class _Server(ThreadingHTTPServer):
    daemon_threads      = True
    allow_reuse_address = False         # on Windows this would let another program share the port

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)     # HTTPServer's version does a slow DNS lookup

    def verify_request(self, request, client_address) -> bool:
        return ipaddress.ip_address(client_address[0]).is_private       # includes loopback

    def handle_error(self, request, client_address) -> None:
        pass                            # dropped connections; there is no console to log to


class RemoteServer:
    """
    get_token()                current secret
    get_state() -> dict        for display on the phone; may raise TimeoutError
    run(action, value) -> bool False if the action is unknown or the value invalid
    All three are called from server threads.
    """

    def __init__(self, get_token: Callable[[], str], get_state: Callable[[], dict],
                 run: Callable[[str, object], bool], host: str = "0.0.0.0", port: int = PORT):
        self._get_token, self._get_state, self._run = get_token, get_state, run
        self._address = (host, port)
        self._server: Optional[_Server] = None
        self.last_seen: Optional[float] = None      # time.monotonic() of the last valid request

    @property
    def active(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        """Raises OSError if the port can't be opened."""
        if self._server is None:
            self.last_seen = None
            self._server = _Server(self._address, self._handler())
            threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.1},
                             daemon=True, name="phone-remote").start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        remote = self
        icon = io.BytesIO()
        make_logo(180).save(icon, "PNG")

        class Handler(BaseHTTPRequestHandler):
            timeout = 10                            # don't let an idle connection hold a thread
            server_version, sys_version = "Caffeinated", ""

            def log_message(self, *args) -> None:
                pass                                # would write to stderr, which a windowed app lacks

            def _route(self) -> Optional[str]:
                """What follows /r/<token>/, or None if the token is wrong."""
                parts = self.path.split("?")[0].split("/", 3)
                if len(parts) != 4 or parts[1] != "r" or \
                        not hmac.compare_digest(parts[2].encode(), remote._get_token().encode()):
                    return None
                remote.last_seen = time.monotonic()
                return parts[3]

            def _reply(self, code: int, body: bytes = b"", kind: str = "text/plain") -> None:
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                 "connect-src 'self'; img-src 'self'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(body)

            def _reply_state(self) -> None:
                try:
                    self._reply(200, json.dumps(remote._get_state()).encode(), "application/json")
                except TimeoutError:
                    self._reply(503)

            def do_GET(self) -> None:
                route = self._route()
                if route == "":
                    self._reply(200, PAGE.encode(), "text/html; charset=utf-8")
                elif route == "state":
                    self._reply_state()
                elif route == "icon.png":
                    self._reply(200, icon.getvalue(), "image/png")
                else:
                    self._reply(404)

            def do_POST(self) -> None:
                if self._route() != "do":
                    return self._reply(404)
                try:
                    size = int(self.headers.get("Content-Length", ""))
                    if not 0 < size <= MAX_BODY:
                        return self._reply(400)
                    msg = json.loads(self.rfile.read(size))
                    ok  = remote._run(msg["action"], msg.get("value"))
                except TimeoutError:
                    return self._reply(503)
                except (ValueError, KeyError, TypeError, AttributeError):
                    ok = False
                self._reply_state() if ok else self._reply(400)

        return Handler
