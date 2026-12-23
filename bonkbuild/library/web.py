"""Reads pages the way a guest should: it asks robots.txt, waits between pages, and stops when a site says no."""

from __future__ import annotations

import gzip
import hashlib
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

NAME = "parts-library/0.1 (open source, follows robots.txt)"
BIGGEST = 700_000_000


class Refused(RuntimeError):
    """The site doesn't want this read, or not now."""


class _Moved(urllib.request.HTTPRedirectHandler):
    """A page may send us on, but only to where we may go."""

    def __init__(self, ok: Callable[[str], bool]):
        self.ok = ok

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if not self.ok(newurl):
            raise Refused(f"it sends us on to {newurl}, which isn't a public page")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Web:
    def __init__(self, wait: float = 1.5, keep: Path | None = None, ok: Callable[[str], bool] = lambda url: url.startswith("https://"),
                 again: tuple[int, ...] = (30, 120), days: float = 1e9, offered: dict[str, float] | None = None,
                 timeout: float = 60, rest: float = 0):  # fmt: skip
        self.timeout, self.rest, self.shut = timeout, rest, {}  # type: ignore[var-annotated]
        self.lines: dict[str, threading.Lock] = {}  # several may read at once, but only one at a time from each site
        self.offered = offered or {}  # addresses that a site offers to programs in its terms, and the seconds between two calls. robots.txt is for the rest
        self.days = days  # what is kept for longer is read again
        self.again = again  # seconds before each new try, when a site is busy
        self.wait, self.keep, self.last, self.rules = wait, keep, {}, {}  # type: ignore[var-annotated]
        self.slow: dict[str, float] = {}  # sites that ask for a longer wait
        self.opener = urllib.request.build_opener(_Moved(ok))

    def _open(self, url: str, to: Path | None = None) -> bytes:
        with self.lines.setdefault(urlsplit(url).netloc, threading.Lock()):
            return self._read(url, to)

    def _read(self, url: str, to: Path | None) -> bytes:
        host = urlsplit(url).netloc
        time.sleep(max(0.0, self.last.get(host, 0) + self.slow.get(host, self.wait) - time.monotonic()))
        try:
            with self.opener.open(urllib.request.Request(url, headers={"User-Agent": NAME, "Accept-Encoding": "gzip"}), timeout=self.timeout) as r:
                if to:
                    with to.open("wb") as f:
                        n = 0
                        while part := r.read(1 << 20):
                            n += len(part)
                            if n > BIGGEST:
                                raise Refused(f"{url} is too big")
                            f.write(part)
                    return b""
                data = r.read(60_000_000)
                return gzip.decompress(data) if r.headers.get("Content-Encoding") == "gzip" else data
        finally:
            self.last[host] = time.monotonic()

    def may(self, url: str) -> bool:
        p = urlsplit(url)
        if wait := next((w for start, w in self.offered.items() if url.startswith(start)), None):
            self.slow[p.netloc] = wait
            return True
        with self.lines.setdefault(f"robots.txt of {p.netloc}", threading.Lock()):
            return self._rules(url).can_fetch(NAME, url)

    def _rules(self, url: str) -> RobotFileParser:
        p = urlsplit(url)
        if p.netloc not in self.rules:
            rules = RobotFileParser()
            try:
                rules.parse(self._open(f"{p.scheme}://{p.netloc}/robots.txt").decode("utf-8", "replace").splitlines())
            except urllib.error.HTTPError as e:
                rules.parse([] if e.code == 404 else ["User-agent: *", "Disallow: /"])
            self.rules[p.netloc] = rules
            if asked := rules.crawl_delay(NAME):
                self.slow[p.netloc] = max(self.wait, min(60.0, float(asked)))
        return self.rules[p.netloc]

    def text(self, url: str) -> str:
        return self.get(url).decode("utf-8", "replace")

    def get(self, url: str) -> bytes:
        name = "".join(c if c.isalnum() else "_" for c in url.split("://", 1)[1])
        if len(name) > 180:  # too long for some disks, and two addresses can end the same
            name = f"{hashlib.sha256(url.encode()).hexdigest()[:16]}_{name[-160:]}"
        kept = self.keep / name if self.keep else None
        if kept and kept.exists() and time.time() - kept.stat().st_mtime < self.days * 86400:
            return kept.read_bytes()
        if not self.may(url):
            raise Refused(f"robots.txt of {urlsplit(url).netloc} asks us to leave {urlsplit(url).path} alone")
        if time.monotonic() < self.shut.get(urlsplit(url).netloc, 0):
            raise Refused(f"{urlsplit(url).netloc} asked us a moment ago to come back later")
        for again in (*self.again, None):
            try:
                data = self._open(url)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    asked = str(e.headers.get("Retry-After") or "0")
                    pause = int(asked) if asked.isdigit() else 0
                    if again is None or self.rest and pause > 3 * again:  # somebody waits for the answer, so we go on without this site
                        self.shut[urlsplit(url).netloc] = time.monotonic() + (pause or self.rest)
                        raise Refused(f"{urlsplit(url).netloc} asks us to come back later") from e
                    time.sleep(min(600, max(again, pause)))
                    continue
                raise
        if kept:
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(data)
        return data

    def save(self, url: str, to: Path) -> Path:
        if not self.may(url):
            raise Refused(f"robots.txt of {urlsplit(url).netloc} asks us to leave {urlsplit(url).path} alone")
        to.parent.mkdir(parents=True, exist_ok=True)
        if not to.exists():
            self._open(url, to)
        return to
