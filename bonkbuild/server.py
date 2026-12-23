"""Local web server: static files, POST /api and the files of finished designs. Standard library only, listens on this machine only."""

from __future__ import annotations

import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import agents, workshop
from .api import handle, handle_json
from .library.update import freshen

MAX_BODY = 34_000_000  # a picture and a logo of 12 MB each, in base64


def answer(req: dict) -> dict:
    op = req.get("op") if isinstance(req, dict) else None
    return next((m.handle for m in (workshop, agents) if op in m.OPS), handle)(req)


def web_dir() -> Path:
    here = Path(__file__).resolve().parent
    repo = here.parent / "web"
    return repo if repo.is_dir() else here / "_data" / "web"


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm"}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(web_dir()), **kw)

    def _host_ok(self) -> bool:
        """Refuse other host names, so a website can't reach this server by rebinding its DNS to 127.0.0.1."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:
        if not self._host_ok():
            return self.send_error(403)
        if self.path == "/api":
            return self._json('{"ok": true, "engine": "native"}')
        if self.path.startswith("/designs/"):
            return self._file(unquote(self.path.removeprefix("/designs/")))
        super().do_GET()

    def do_POST(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        if not self._host_ok() or self.path != "/api" or self.headers.get("Content-Type") != "application/json":
            return self.send_error(403)
        if n > MAX_BODY:
            return self.send_error(413)
        self._json(handle_json(self.rfile.read(n).decode("utf-8", "replace"), answer))

    def _json(self, text: str) -> None:
        self._send(text.encode(), "application/json")

    def _file(self, path: str) -> None:
        body = workshop.file(path)
        if body is None:
            return self.send_error(404)
        if path.endswith(".png"):
            self._send(body, "image/png")
        else:
            self._send(body, "application/octet-stream", {"Content-Disposition": "attachment"})

    def _send(self, body: bytes, kind: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a) -> None:
        pass


def serve(port: int, out: Path = workshop.OUT) -> None:
    workshop.OUT = out
    threading.Thread(target=freshen, daemon=True).start()
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as s:
        print(f"Bonkbuild is at http://127.0.0.1:{port}  (Ctrl+C to stop)")
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
