"""A local, password-free door to a residential proxy, for yt-dlp and the ffmpeg it runs.

ffmpeg (yt-dlp's downloader for --download-sections) sends its CONNECT without credentials and waits for a 407 that
some providers never send — Evomi answers 400, so every section failed (10-13) while yt-dlp's own requests passed.
Through this door every request carries the provider's credentials, added here.

Each local port keeps its own sticky session — one exit address — because YouTube binds its media links to the
address that asked for them: the info fetch and the section download of one video must leave from the same address.
youtube.py maps a video to a port (port_for), so all of a video's requests share one session, and different videos
spread over many addresses (no single address takes the whole render, the way the Mac's own did).

The upstream is a proxy URL with a {session} placeholder where the provider wants its session id, e.g. Evomi:
    http://USER:PASS_session-{session}_lifetime-240@core-residential.evomi.com:1000
Without the placeholder every port uses the same credentials (the provider's own rotation then decides).

Or a LIST of fixed proxies (YTDLP_PROXIES, the way the Discovery worker reaches YouTube from Fly): one per line or
comma-separated, each a proxy URL or Webshare's export form ip:port:user:pass. Then each port is one proxy of the
list, and a proxy YouTube refuses ("not a bot") is benched for a while (refused()): its videos leave from the next
one. 10-31: of ten Webshare static residential addresses, YouTube refused four and let six through.
Nothing here logs or returns the credentials."""

from __future__ import annotations

import base64
import hashlib
import re
import select
import socket
import ssl
import threading
import time
import urllib.parse

_HEAD_MAX = 64 * 1024


def pool(text: str) -> list:
    """The proxies in a list as proxy URLs: one per line or comma-separated, each a URL or ip:port:user:pass."""
    out = []
    for item in re.split(r"[\s,;]+", str(text or "").strip()):
        if "://" in item:
            out.append(item)
            continue
        p = item.split(":")
        if len(p) == 4 and p[1].isdigit():
            q = lambda s: urllib.parse.quote(s, safe="")        # noqa: E731
            out.append(f"http://{q(p[2])}:{q(p[3])}@{p[0]}:{p[1]}")
        elif len(p) == 2 and p[1].isdigit():
            out.append(f"http://{p[0]}:{p[1]}")
    return out


def _is_list(upstream: str) -> bool:
    """A list of fixed proxies rather than one provider address (with or without {session})."""
    s = str(upstream or "").strip()
    return len(pool(s)) > 1 or ("://" not in s and len(pool(s)) == 1)


class Relay:
    def __init__(self, upstream: str, sessions: int = 16, salt: str = "frt"):
        self.listed = _is_list(upstream)
        self.ups = []                                         # (host, port, user, password) per proxy
        for url in (pool(upstream) if self.listed else [upstream]):
            u = urllib.parse.urlsplit(url)
            if not u.hostname or not u.port:
                raise ValueError("the proxy needs a host and a port")
            self.ups.append((u.hostname, int(u.port), urllib.parse.unquote(u.username or ""),
                             urllib.parse.unquote(u.password or "")))
        if not self.ups:
            raise ValueError("no proxy in the list")
        self.n = len(self.ups) if self.listed else max(1, int(sessions))
        self.benched: dict = {}                               # a listed proxy YouTube refused -> until when
        self._last: dict = {}                                 # key -> (session, exit) it was last given
        self.salt = "".join(ch for ch in str(salt) if ch.isalnum())[:4] or "frt"
        self.ports: list = []
        self._socks: list = []
        self._lock = threading.Lock()
        self.alive = False
        # an exit that reaches the rest of the web may still not reach YouTube (10-13: one of 16 timed out on
        # youtube.com while ip.evomi.com answered): each session is checked against YouTube before use and every
        # 10 minutes, and one that fails gets a new generation — a new session id, so a new exit
        self.gen = [0] * self.n
        self.checked = [0.0] * self.n
        self._ilocks = [threading.Lock() for _ in range(self.n)]
        self.check_host = "www.youtube.com"

    # ── the sessions ─────────────────────────────────────────────────────────────────────────────
    def _session(self, i: int) -> str:
        g, b36 = self.gen[i], ""
        while g:
            g, r = divmod(g, 36)
            b36 = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + b36
        return f"{self.salt}{i:03d}{b36}"[:10]                # 6-10 letters and digits (Evomi's rule)

    def _up(self, i: int) -> tuple:
        """(host, port, user, password) session i goes through: a list's proxies in turn (a new generation is the
        next one), or the one provider address"""
        return self.ups[(i + self.gen[i]) % len(self.ups)] if self.listed else self.ups[0]

    def exit_of(self, i: int) -> str:
        """the exit session i leaves from: the list's proxy number, or the provider session id"""
        return f"p{(i + self.gen[i]) % len(self.ups)}" if self.listed else self._session(i)

    def _check(self, i: int, timeout: float = 8.0) -> bool:
        """whether session i reaches YouTube now: CONNECT, TLS, HEAD /generate_204 within `timeout`"""
        t0 = time.time()
        up = None
        try:
            up = socket.create_connection(self._up(i)[:2], timeout=timeout)
            h = self.check_host.encode("ascii")
            up.sendall(b"CONNECT " + h + b":443 HTTP/1.1\r\nHost: " + h + b":443\r\nProxy-Authorization: Basic " +
                       self._auth(i).encode("ascii") + b"\r\n\r\n")
            resp = b""
            while b"\r\n\r\n" not in resp and len(resp) < _HEAD_MAX:
                d = up.recv(4096)
                if not d:
                    return False
                resp += d
            if b" 200" not in resp.split(b"\r\n", 1)[0]:
                return False
            up.settimeout(max(1.0, timeout - (time.time() - t0)))
            tls = ssl.create_default_context().wrap_socket(up, server_hostname=self.check_host)
            up = tls
            tls.sendall(b"HEAD /generate_204 HTTP/1.1\r\nHost: " + h + b"\r\nConnection: close\r\n\r\n")
            first = tls.recv(64)
            return first.startswith(b"HTTP/") and b" 204" in first.split(b"\r\n", 1)[0]
        except (OSError, ssl.SSLError, ValueError):
            return False
        finally:
            if up is not None:
                try:
                    up.close()
                except OSError:
                    pass

    def ready(self, i: int, tries: int = 4) -> None:
        """make sure session i reaches YouTube (checked in the last 10 minutes), moving it to new exits if not"""
        with self._ilocks[i]:
            if time.time() - self.checked[i] < 600:
                return
            for _ in range(max(1, tries)):
                if self._check(i):
                    self.checked[i] = time.time()
                    return
                self.gen[i] += 1                              # a new session id: a new exit

    def suspect(self, i: int) -> None:
        """a call through session i failed at the proxy: checked again before its next use"""
        self.checked[i] = 0.0

    def _auth(self, i: int) -> str:
        sid = self._session(i)
        _, _, user, pw = self._up(i)
        user = user.replace("{session}", sid)
        pw = pw.replace("{session}", sid)
        return base64.b64encode(f"{user}:{pw}".encode("utf-8")).decode("ascii")

    def _free(self, i: int) -> int:
        """session i, or — when its listed proxy is benched — the next session whose proxy is not (all benched: the
        one free again soonest)"""
        if not self.listed or not self.benched:
            return i
        now, best = time.time(), None
        for step in range(self.n):
            j = (i + step) % self.n
            until = self.benched.get(self.exit_of(j), 0.0)
            if until <= now:
                return j
            if best is None or until < best[0]:
                best = (until, j)
        return best[1]

    def port_for(self, key: str = "") -> int:
        """the local port of the session a key (a video id) keeps"""
        if not self.ports:
            raise RuntimeError("the relay is not running")
        if not key:
            with self._lock:
                self._rr = (getattr(self, "_rr", -1) + 1) % len(self.ports)
                return self.ports[self._free(self._rr)]
        h = int(hashlib.sha1(str(key).encode("utf-8")).hexdigest()[:8], 16)
        i = self._free(h % len(self.ports))
        if self.check_host:
            self.ready(i)
        with self._lock:
            if len(self._last) > 5000:
                self._last.clear()
            self._last[str(key)] = (i, self.exit_of(i))
        return self.ports[i]

    def refused(self, key: str, bench_s: float = 1800.0) -> None:
        """YouTube refused a call made for `key` ("not a bot"): a listed proxy is benched for `bench_s`, a provider
        session gets a new id (a new exit) — the key's next call leaves from another address"""
        with self._lock:
            got = self._last.get(str(key))
            if got is None:
                return
            i, ex = got
            if self.listed:
                self.benched[ex] = time.time() + max(60.0, float(bench_s))
            elif self.exit_of(i) == ex:
                self.gen[i] += 1
                self.checked[i] = 0.0

    def url_for(self, key: str = "") -> str:
        return f"http://127.0.0.1:{self.port_for(key)}"

    def session_for(self, key: str = "") -> str:
        """the session (exit address) a key keeps — the same in every process (the ports are not)"""
        return self.exit_of(self.ports.index(self.port_for(key))) if key else ""

    # ── serving ──────────────────────────────────────────────────────────────────────────────────
    def start(self) -> "Relay":
        if self.alive:
            return self
        self.alive = True                      # before the accept threads start: they run while it is set
        for i in range(self.n):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 0))
            s.listen(64)
            self._socks.append(s)
            self.ports.append(s.getsockname()[1])
            threading.Thread(target=self._accept, args=(s, i), daemon=True, name=f"proxyrelay-{i}").start()
        return self

    def stop(self) -> None:
        self.alive = False
        for s in self._socks:
            try:
                s.close()
            except OSError:
                pass

    def _accept(self, s: socket.socket, i: int) -> None:
        while self.alive:
            try:
                c, _ = s.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(c, i), daemon=True).start()

    def _serve(self, c: socket.socket, i: int) -> None:
        up = None
        try:
            c.settimeout(60)
            head = b""
            while b"\r\n\r\n" not in head:
                d = c.recv(4096)
                if not d:
                    return
                head += d
                if len(head) > _HEAD_MAX:
                    return
            head, rest = head.split(b"\r\n\r\n", 1)
            lines = head.split(b"\r\n")
            parts = lines[0].split(b" ")
            if len(parts) < 3:
                return
            method, target = parts[0].upper(), parts[1]
            up = socket.create_connection(self._up(i)[:2], timeout=15)
            auth = f"Proxy-Authorization: Basic {self._auth(i)}".encode("ascii")
            if method == b"CONNECT":
                up.sendall(b"CONNECT " + target + b" HTTP/1.1\r\nHost: " + target + b"\r\n" + auth +
                           b"\r\nProxy-Connection: keep-alive\r\n\r\n")
                resp = b""
                while b"\r\n\r\n" not in resp:
                    d = up.recv(4096)
                    if not d:
                        break
                    resp += d
                    if len(resp) > _HEAD_MAX:
                        break
                c.sendall(resp if resp else b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                if b" 200" not in resp.split(b"\r\n", 1)[0]:
                    self.suspect(i)
                    return
                if rest:
                    up.sendall(rest)
            else:
                # a plain-http request (absolute URL): the same head with our credentials instead of any it had
                keep = [ln for ln in lines[1:] if not ln.lower().startswith(b"proxy-authorization:")]
                up.sendall(b"\r\n".join([lines[0]] + keep + [auth]) + b"\r\n\r\n" + rest)
            if not self._pipe(c, up):
                self.suspect(i)                               # the exit went quiet before it answered at all
        except (OSError, ValueError):
            self.suspect(i)
        finally:
            for x in (c, up):
                if x is not None:
                    try:
                        x.close()
                    except OSError:
                        pass

    @staticmethod
    def _pipe(a: socket.socket, b: socket.socket) -> bool:
        """copy both ways until either side closes or 90 s pass in silence; False when the client asked something
        and the exit never answered (30 s) — that exit is suspect"""
        a.settimeout(None)
        b.settimeout(None)
        socks, sent, got = [a, b], 0, 0
        while True:
            r, _, x = select.select(socks, [], socks, 30 if sent and not got else 90)
            if x or not r:
                return not (sent and not got)
            for s in r:
                try:
                    d = s.recv(65536)
                except OSError:
                    return not (sent and not got)
                if not d:
                    return not (sent and not got) or s is a
                if s is b:
                    got += len(d)
                else:
                    sent += len(d)
                try:
                    (b if s is a else a).sendall(d)
                except OSError:
                    return not (sent and not got)


_RELAY: dict = {}
_RELAY_LOCK = threading.Lock()


def relay(upstream: str, sessions: int = 16) -> Relay:
    """the running relay for this upstream (started on first use, one per process)"""
    with _RELAY_LOCK:
        r = _RELAY.get(upstream)
        if r is None or not r.alive:
            r = Relay(upstream, sessions).start()
            _RELAY[upstream] = r
        return r
