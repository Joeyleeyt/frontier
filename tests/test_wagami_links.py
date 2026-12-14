#!/usr/bin/env python3
"""tests/test_wagami_links.py — Wagami's "links" media flow (10-21: wagami.clip / download / audio and youtube's
_wagami_clip) against a fake Wagami on 127.0.0.1: real HTTP with byte ranges, real ffmpeg cuts, offline.

    /usr/bin/python3 -m unittest tests.test_wagami_links -v

What it holds to (Zavy 10-18, JamesWatson 10-19, measured 10-21): every media order sends "delivery": "links"; the cut
is made here from the link (a stream copy that starts on the very frame asked for); a link that stalls is read on with
a Range from the byte it had, a slow one is never cut off; a dead one gives up in seconds; five failures in a row rest
the clips; the old file flow only after a 409 files_only (poll_after_s, no delete of a clip still wanted, a busy file
ordered once more, the keyframe pre-roll trimmed); a long media queue, an outage and busy slots never hold a cut up.
"""

import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import speedlog  # noqa: E402
import wagami  # noqa: E402
import youtube as yt  # noqa: E402

KEY = "ytg_TESTKEY_links_never_shown_0123456789"
ENV = ("WAGAMI_API_KEY", "FRONTIER_FAST_WAGAMI", "WAGAMI_CLIPS", "WAGAMI_STALL_S", "WAGAMI_CLIP_ERRORS",
       "WAGAMI_CLIP_REST_S", "WAGAMI_LINK_REUSE", "WAGAMI_CLIP_WAIT_S", "WAGAMI_QUEUE_MAX_S", "WAGAMI_SLOT_WAIT_S",
       "WAGAMI_CONCURRENCY", "WAGAMI_PER_MIN", "WAGAMI_REST_FAILS", "WAGAMI_RESUMES", "WAGAMI_CUT_COPY",
       "FRONTIER_FAST_CUT_COPY", "FRONTIER_FOOTAGE_CACHE", "FRONTIER_FAST_STORY_CACHE", "FRONTIER_FAST_NEG_CACHE",
       "WAGAMI_LINKS_FILE", "WAGAMI_LINK_CACHE")
FPS, GOP, SRC_S = 30, 60, 30.0                      # the fake video: 30 fps, a keyframe every 2 s, 30 s long
HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _gray(path, t=None, n=0) -> bytes:
    """Frame n of `path` (after an accurate seek to t), 64x36 grey."""
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{t:.4f}"] if t is not None else []) + [
        "-i", str(path), "-vf", f"select=eq(n\\,{n}),scale=64:36,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    return subprocess.run(cmd, capture_output=True).stdout


def _diff(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a)) if a and b and len(a) == len(b) else 999.0


def _frame_at(clip, src, t) -> int:
    """Which source frame the clip's first frame is, in frames from the one at t (-3..+3) — the source's frames by
    their index from its start, no seek (a seek to a rounded time can land on the same frame twice)."""
    n0 = int(round(t * FPS))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vf",
                          f"select=between(n\\,{max(0, n0 - 3)}\\,{n0 + 3}),scale=64:36,format=gray", "-fps_mode",
                          "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    size = 64 * 36
    frames = {max(0, n0 - 3) + i: raw[i * size:(i + 1) * size] for i in range(len(raw) // size)}
    first = _gray(clip)
    return min(frames, key=lambda n: (_diff(first, frames[n]), abs(n - n0))) - n0


class Fake:
    """The fake Wagami: the API and the media links, with switches the tests turn."""

    def __init__(self, root: Path, video: Path, sound: Path):
        self.root, self.video, self.sound = root, video, sound
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.reset()

    def reset(self):
        self.orders, self.media, self.polls, self.deletes, self.files = [], [], [], [], {}
        self.order_answers = []          # canned answers for the next orders: (status, body, headers)
        self.media_mode = "ok"           # ok | stall_once | stall_forever | slow | gone
        self.stall_at = 0
        self.stall_s = 0.0
        self.stalled = False
        self.stall_any = False           # stall a read from byte 0 too (else only a ranged read past the index)
        self.files_only = False
        self.file_states = []            # what GET /v1/files/<id> answers, in turn (the last one repeats)
        self.making = getattr(self, "making", {})       # pre-roll file -> the lock of the one thread making it
        self.queue_wait = 0
        self.caps = {"per_min": 180, "max_concurrent": 6, "daily_downloads": 1200, "max_seconds": 0}

    # (the handler calls these)
    def clip_order(self, body: dict):
        with self.lock:
            self.orders.append(body)
            canned = self.order_answers.pop(0) if self.order_answers else None
        if canned:
            return canned
        if body.get("delivery") != "links":
            if not self.files_only:
                return 409, {"ok": False, "class": "links_only", "update_required": True,
                             "error": "media moved to your side: send delivery links",
                             "example": {"ref": body.get("ref"), "start": body.get("start"), "end": body.get("end"),
                                         "delivery": "links"}}, {}
            fid = f"f_{len(self.files) + 1:04d}"
            self.files[fid] = dict(body)
            # the file is made in the background, as Wagami's queue made it: its status says "preparing" until it is
            # there (made inside the content request, a loaded Mac took longer than the client's stall rule)
            threading.Thread(target=self.preroll_file, args=(fid,), daemon=True).start()
            return 202, {"ok": True, "file": {"id": fid, "status": "queued", "poll_after_s": 1}}, {}
        if self.files_only:
            return 409, {"ok": False, "class": "files_only", "error": "links are switched off for a while"}, {}
        tok = f"tok{len(self.orders):04d}abcdef"
        size = self.video.stat().st_size
        return 200, {"ok": True, "kind": "clip", "video": {"id": body.get("ref"), "duration": SRC_S},
                     "streams": [{"kind": "video", "url": f"/v1/media/{tok}", "format_id": "v180", "ext": "mp4",
                                  "codec": "avc1.42C00D", "width": 320, "height": 180, "fps": FPS, "size": size}],
                     "cut": {"start": body.get("start"), "end": body.get("end")}, "expires_in": 18000}, {}

    def preroll_file(self, fid: str) -> Path:
        """What the old server made: from the keyframe before `start` to `end`, the pre-roll in the picture."""
        b = self.files[fid]
        a, e = float(b["start"]), float(b["end"])
        out = self.root / f"{fid}_{a:.2f}_{e:.2f}.mp4"                     # (fids start again in every test)
        with self.lock:
            busy = self.making.setdefault(str(out), threading.Lock())
        with busy:                                                         # (one maker; a reader waits for it)
            if not out.exists():
                k = math.floor(a * FPS / GOP) * GOP / FPS
                tmp = out.with_name(out.stem + ".making.mp4")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{k:.3f}", "-i", str(self.video), "-t",
                                f"{e - k:.3f}", "-c:v", "libx264", "-preset", "ultrafast", "-g", str(GOP), "-an",
                                str(tmp)], check=True)
                tmp.replace(out)
        return out

    def file_ready(self, fid: str) -> bool:
        b = self.files.get(fid) or {}
        return (self.root / f"{fid}_{float(b.get('start', 0)):.2f}_{float(b.get('end', 0)):.2f}.mp4").exists()


def _handler(fake: Fake):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def _json(self, st, body, headers=None):
            raw = json.dumps(body).encode()
            self.send_response(st)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Request-Id", "rid-test-0001")
            for k, v in (headers or {}).items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(raw)

        def _authed(self) -> bool:
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                self._json(401, {"ok": False, "error": "unknown key"})
                return False
            return True

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if not self._authed():
                return
            p = self.path.split("?")[0]
            if p == "/v1/clip":
                st, ans, hdr = fake.clip_order(body)
                return self._json(st, ans, hdr)
            if p in ("/v1/download", "/v1/audio"):
                with fake.lock:
                    fake.orders.append(dict(body, _path=p))
                if body.get("delivery") != "links":
                    return self._json(409, {"ok": False, "class": "links_only", "error": "send delivery links"})
                streams = [{"kind": "audio", "url": "/v1/media/sound0001", "ext": "m4a"}]
                if p == "/v1/download":
                    streams.insert(0, {"kind": "video", "url": "/v1/media/pict0001", "ext": "mp4"})
                ans = {"ok": True, "kind": p.rsplit("/", 1)[1], "video": {"id": body.get("ref"), "duration": SRC_S},
                       "streams": streams, "expires_in": 18000}
                if body.get("start") is not None:
                    ans["cut"] = {"start": body["start"], "end": body["end"]}
                return self._json(200, ans)
            if p.startswith("/v1/files/") and p.endswith("/delete"):
                with fake.lock:
                    fake.deletes.append(p.split("/")[3])
                return self._json(200, {"ok": True, "file": {"status": "deleted"}})
            self._json(404, {"ok": False, "error": "no such route"})

        def do_GET(self):
            p = self.path.split("?")[0]
            if p.startswith("/v1/media/"):
                return self._media(p)
            if not self._authed():
                return
            if p == "/v1/limits":
                return self._json(200, {"ok": True, "limits": {"per_min_left": 100, "daily_requests_left": 9000,
                                                                "daily_downloads_left": 1000}, "caps": fake.caps})
            if p == "/v1/health":
                return self._json(200, {"ok": True, "status": "ok", "media_queue": {"wait_s": fake.queue_wait}})
            if p.startswith("/v1/files/") and p.endswith("/content"):
                return self._send(fake.preroll_file(p.split("/")[3]))
            if p.startswith("/v1/files/"):
                fid = p.split("/")[3]
                with fake.lock:
                    fake.polls.append(fid)
                    k = sum(1 for x in fake.polls if x == fid) - 1
                    states = fake.file_states or [{"status": "ready"}]
                    s = dict(states[min(k, len(states) - 1)])
                if s.get("status") == "ready" and not fake.file_ready(fid):
                    s = {"status": "preparing", "poll_after_s": 1}            # (still being made)
                return self._json(200, {"ok": True, "file": dict({"id": fid}, **s)})
            self._json(404, {"ok": False, "error": "no such route"})

        def _media(self, p):
            with fake.lock:
                fake.media.append((p, self.headers.get("Range") or "", self.headers.get("Authorization") or ""))
            if fake.media_mode == "gone":
                return self._json(404, {"ok": False, "error": "this link ended: order again"})
            return self._send(fake.sound if "sound" in p else fake.video)

        def _send(self, path: Path):
            size = path.stat().st_size
            a, b, st = 0, size - 1, 200
            rng = self.headers.get("Range") or ""
            if rng.startswith("bytes="):
                lo, _, hi = rng[6:].partition("-")
                a = int(lo) if lo else max(0, size - int(hi))
                b = min(size - 1, int(hi)) if (lo and hi) else size - 1
                st = 206
            if a >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(st)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if st == 206:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            with open(path, "rb") as fh:
                fh.seek(a)
                pos = a
                while pos <= b and not fake.stop.is_set():
                    chunk = fh.read(min(16384, b - pos + 1))
                    if not chunk:
                        break
                    mode = fake.media_mode
                    if mode in ("stall_once", "stall_forever") and pos + len(chunk) > fake.stall_at and (
                            mode == "stall_forever" or not fake.stalled) and (a > 0 or fake.stall_any):
                        cut = max(0, fake.stall_at - pos)
                        try:
                            self.wfile.write(chunk[:cut])
                            self.wfile.flush()
                        except OSError:
                            return
                        fake.stalled = True
                        fake.stop.wait(fake.stall_s if mode == "stall_once" else 3600)
                        return                                 # the connection drops
                    if mode == "slow":
                        time.sleep(0.05)                       # ~320 KB/s, never a pause near the stall rule
                    try:
                        self.wfile.write(chunk)
                    except OSError:
                        return
                    pos += len(chunk)
    return H


@unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg and ffprobe")
class LinksBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="wagami_links_"))
        cls.src = cls.root / "src.mp4"
        cls.snd = cls.root / "snd.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={FPS}",
                        "-t", str(SRC_S), "-c:v", "libx264", "-preset", "ultrafast", "-g", str(GOP), "-keyint_min",
                        str(GOP), "-sc_threshold", "0", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(cls.src)],
                       check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                        "-t", str(SRC_S), "-c:a", "aac", "-b:a", "96k", str(cls.snd)], check=True)
        cls.fake = Fake(cls.root, cls.src, cls.snd)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(cls.fake))
        cls.server.daemon_threads = True
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.fake.stop.set()
        cls.server.shutdown()
        shutil.rmtree(cls.root, ignore_errors=True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wagami_links_t_"))
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ.update(WAGAMI_API_KEY=KEY, WAGAMI_STALL_S="1.5", FRONTIER_FOOTAGE_CACHE=str(self.tmp / "fm"),
                          WAGAMI_LINKS_FILE=str(self.tmp / "wagami_links.json"))
        self.fake.reset()
        self.fake.stop.clear()
        self._p = [mock.patch.object(wagami, "BASE", self.url),
                   mock.patch.object(wagami, "STATE_FILE", self.tmp / "wagami_state.json")]
        for p in self._p:
            p.start()
        wagami.reset()
        yt._WCOUNT.clear()
        speedlog.set_job(self.tmp)

    def tearDown(self):
        self.fake.stop.set()                                   # a stalled answer lets go
        for p in self._p:
            p.stop()
        speedlog.set_job(None)
        wagami.reset()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def events(self, kind):
        f = self.tmp / "_events.jsonl"
        if not f.exists():
            return []
        return [d for d in (json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()) if d.get("kind") == kind]


class LinksFlowTest(LinksBase):
    def test_links_flow_cuts_the_exact_range_without_an_encode(self):
        info = {}
        out = wagami.clip("abcdefghijk", 7.3, 13.3, self.tmp / "c.mp4", height=1080, info=info)
        w, h, d = wagami._probe(out)
        self.assertEqual((w, h), (320, 180))
        self.assertLess(abs(d - 6.0), 0.12)
        self.assertEqual(_frame_at(out, self.src, 7.3), 0)                     # the very frame asked for
        self.assertEqual(self.fake.orders, [{"ref": "abcdefghijk", "start": 7.3, "end": 13.3, "audio": False,
                                             "delivery": "links", "height": 1080}])
        self.assertTrue(any(r.startswith("bytes=") for _, r, _ in self.fake.media))   # byte ranges, not the file
        self.assertTrue(all(not auth for _, _, auth in self.fake.media))      # the key never goes to a link
        self.assertEqual((info["how"], info["expect_s"]), ("links", 6.0))
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
                                "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
        self.assertEqual(probe, "h264")
        self.assertFalse(list(self.tmp.glob("*.part*")))

    def test_the_encode_when_copy_is_off(self):
        out = wagami.clip("abcdefghijk", 7.3, 13.3, self.tmp / "c.mp4", copy=False)
        self.assertLess(abs(wagami._probe(out)[2] - 6.0), 0.05)
        self.assertEqual(_frame_at(out, self.src, 7.3), 0)

    def test_every_section_of_a_video_comes_from_one_link(self):
        a, b = {}, {}
        wagami.clip("abcdefghijk", 2.0, 6.0, self.tmp / "a.mp4", info=a)
        wagami.clip("abcdefghijk", 20.5, 26.5, self.tmp / "b.mp4", info=b)
        self.assertEqual(len(self.fake.orders), 1)                             # one download a video, not a shot
        self.assertEqual((a["how"], b["how"]), ("links", "links_reused"))
        self.assertEqual(_frame_at(self.tmp / "b.mp4", self.src, 20.5), 0)
        os.environ["WAGAMI_LINK_REUSE"] = "0"
        wagami.clip("abcdefghijk", 10.0, 14.0, self.tmp / "c.mp4")
        self.assertEqual(len(self.fake.orders), 2)

    def test_a_link_outlives_the_process(self):
        # footage express: a restarted render (or the next process) cuts from the link this computer ordered
        wagami.clip("abcdefghijk", 2.0, 6.0, self.tmp / "a.mp4")
        self.assertEqual(len(self.fake.orders), 1)
        wagami._LINKS.clear()                                                # another process of this computer
        info = {}
        out = wagami.clip("abcdefghijk", 8.0, 12.0, self.tmp / "b.mp4", info=info)
        self.assertEqual(len(self.fake.orders), 1)                           # no second download
        self.assertEqual((info["how"], wagami.count().get("links_from_disk")), ("links_reused", 1))
        self.assertEqual(_frame_at(out, self.src, 8.0), 0)
        f = Path(os.environ["WAGAMI_LINKS_FILE"])
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)                   # a bearer link: this user's only
        self.assertNotIn(KEY, f.read_text(encoding="utf-8"))                # the key never, only a hash of it
        with mock.patch.dict(os.environ, {"WAGAMI_API_KEY": "ytg_another_key_000000000000"}):
            self.assertEqual(wagami._disk_links(), {})                      # another key never reads them
        d = json.loads(f.read_text(encoding="utf-8"))
        kid = next(iter(d))
        d[kid]["abcdefghijk|1080"] = dict(d[kid]["abcdefghijk|best"], until=time.time() - 1)
        f.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(sorted(wagami._disk_links()), ["abcdefghijk|best"])  # an ended link is left out
        os.environ["WAGAMI_LINK_CACHE"] = "0"
        wagami._LINKS.clear()
        wagami.clip("abcdefghijk", 14.0, 18.0, self.tmp / "c.mp4")
        self.assertEqual(len(self.fake.orders), 2)                           # off: the process's own links only

    def test_a_section_past_the_end_is_cut_to_the_end(self):
        info = {}
        out = wagami.clip("abcdefghijk", 26.0, 33.0, self.tmp / "c.mp4", info=info)
        self.assertEqual(info["expect_s"], 4.0)
        self.assertLess(abs(wagami._probe(out)[2] - 4.0), 0.12)
        with self.assertRaises(wagami.WagamiError) as cm:
            wagami.clip("abcdefghijk", 31.0, 35.0, self.tmp / "d.mp4")
        self.assertEqual(cm.exception.kind, "unavailable")                     # the video's, not Wagami's failure
        self.assertEqual(wagami._STATE["clip_errs"], 0)

    def test_an_order_without_links_is_a_409_links_only(self):
        # what Frontier 6.0.1 sent: the server refuses it and says what to send; the update notice is logged once
        with self.assertRaises(wagami.WagamiError) as cm:
            wagami._call("POST", "/v1/clip", {"ref": "abcdefghijk", "start": 1, "end": 5, "delivery": "file"},
                         media=True)
        self.assertEqual((cm.exception.status, cm.exception.cls), (409, "links_only"))
        self.assertEqual(cm.exception.rid, "rid-test-0001")
        ev = self.events("wagami_update_required")
        self.assertEqual(len(ev), 1)
        self.assertIn("delivery", ev[0]["example"])

    def test_a_busy_order_is_waited_out(self):
        self.fake.order_answers = [(429, {"ok": False, "class": "busy", "error": "media is busy"}, {"Retry-After": "1"})]
        t0 = time.time()
        out = wagami.clip("abcdefghijk", 3.0, 7.0, self.tmp / "c.mp4")
        self.assertTrue(out.exists())
        self.assertGreaterEqual(time.time() - t0, 0.9)
        self.assertEqual(len(self.fake.orders), 2)


class StallTest(LinksBase):
    def test_a_stalled_link_is_read_on_from_the_byte_it_had(self):
        # Zavy 10-18: "time out only when no data arrives for a while … resume it with a Range request"
        # (10 s, not 4: a loaded Mac cuts slowly; stall_any: ffmpeg now and then reads from byte 0 without a seek —
        # the stall then has to catch that read too, or no resume is ever asked for)
        self.fake.media_mode, self.fake.stall_s, self.fake.stall_any = "stall_once", 10.0, True
        self.fake.stall_at = int(self.src.stat().st_size * 0.45)              # inside the bytes of [12, 18]
        t0 = time.time()
        out = wagami.clip("abcdefghijk", 12.0, 18.0, self.tmp / "c.mp4")
        took = time.time() - t0
        self.assertLess(abs(wagami._probe(out)[2] - 6.0), 0.12)
        self.assertEqual(_frame_at(out, self.src, 12.0), 0)
        self.assertIn(f"bytes={self.fake.stall_at}-", [r for _, r, _ in self.fake.media])
        self.assertLess(took, 8.0)                                             # 1.5 s without a byte, not the 10 s

    def test_a_slow_link_is_never_cut_off(self):
        self.fake.media_mode = "slow"                                         # bytes keep coming, slowly
        os.environ["WAGAMI_STALL_S"] = "1"
        t0 = time.time()
        out = wagami.clip("abcdefghijk", 1.0, 15.0, self.tmp / "c.mp4")
        self.assertGreater(time.time() - t0, 2.0)                            # longer than 2 x the stall rule
        self.assertLess(abs(wagami._probe(out)[2] - 14.0), 0.12)

    def test_a_dead_link_gives_up_in_seconds_and_youtube_cuts_it(self):
        self.fake.media_mode, self.fake.stall_at, self.fake.stall_any = "stall_forever", 20000, True
        sec = self.tmp / "sections" / "abcdefghijk_1.0_7.0.mp4"
        t0 = time.time()
        self.assertFalse(yt._wagami_clip("abcdefghijk", 1.0, 7.0, sec))
        self.assertLess(time.time() - t0, 12.0)
        self.assertFalse(sec.exists())
        ev = self.events("wagami_clip_failed")
        self.assertEqual(ev[-1]["why"], "network")
        self.assertIn("stalled", ev[-1]["msg"])
        self.assertNotIn("/v1/media/tok", json.dumps(ev))                    # the link itself is never logged

    def test_a_link_that_ended_is_ordered_again(self):
        wagami.clip("abcdefghijk", 2.0, 6.0, self.tmp / "a.mp4")
        self.fake.media_mode = "gone"
        with self.assertRaises(wagami.WagamiError):
            wagami.clip("abcdefghijk", 8.0, 12.0, self.tmp / "b.mp4")         # reused link 404, the new one too
        self.assertEqual(len(self.fake.orders), 2)
        self.fake.media_mode = "ok"
        info = {}
        wagami.clip("abcdefghijk", 8.0, 12.0, self.tmp / "b.mp4", info=info)
        self.assertEqual(info["how"], "links_reused")


class FailureTest(LinksBase):
    def test_five_failures_in_a_row_rest_the_clips_and_a_good_one_resets(self):
        os.environ["WAGAMI_CLIP_REST_S"] = "600"
        bad = (409, {"ok": False, "class": "links_only", "error": "the API moved again"}, {})
        self.fake.order_answers = [bad] * 4
        for k in range(4):
            with self.assertRaises(wagami.WagamiError):
                wagami.clip(f"vid{k:08d}", 1.0, 5.0, self.tmp / f"{k}.mp4")
        wagami.clip("goodvideo01", 1.0, 5.0, self.tmp / "g.mp4")                # a good clip starts the count again
        self.assertEqual(wagami._STATE["clip_errs"], 0)
        self.fake.order_answers = [bad] * 5
        sec = self.tmp / "sec.mp4"
        for k in range(5):
            self.assertFalse(yt._wagami_clip(f"vix{k:08d}", 1.0, 5.0, sec))
        self.assertFalse(wagami.clips_on())
        rest = self.events("wagami_clips_rest")
        self.assertEqual((len(rest), rest[0]["errors"], rest[0]["status"], rest[0]["cls"]), (1, 5, 409, "links_only"))
        failed = self.events("wagami_clip_failed")
        self.assertEqual(failed[-1]["status"], 409)
        self.assertIn("the API moved again", failed[-1]["msg"])               # Wagami's own words, not just "error"
        n = len(self.fake.orders)
        self.assertFalse(yt._wagami_clip("vixafter001", 1.0, 5.0, sec))      # resting: not asked at all
        self.assertEqual(len(self.fake.orders), n)
        self.assertTrue(wagami.enabled())                                      # searches and metadata go on

    def test_an_outage_never_holds_a_cut_up(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        dead = f"http://127.0.0.1:{s.getsockname()[1]}"
        s.close()                                                              # nothing listens there
        sec = self.tmp / "sec.mp4"
        with mock.patch.object(wagami, "BASE", dead):
            t0 = time.time()
            for k in range(6):
                self.assertFalse(yt._wagami_clip(f"down{k:07d}", 1.0, 5.0, sec))
            self.assertLess(time.time() - t0, 20.0)
        self.assertFalse(wagami.clips_on())                                    # rested after the first failures
        self.assertTrue(self.events("wagami_rest") or self.events("wagami_clips_rest"))

    def test_busy_slots_send_the_cut_to_ytdlp_at_once(self):
        os.environ["WAGAMI_SLOT_WAIT_S"] = "0.2"
        held = 0
        while wagami._FILE_SEM.acquire(blocking=False):
            held += 1
        try:
            t0 = time.time()
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.clip("abcdefghijk", 1.0, 5.0, self.tmp / "c.mp4")
            self.assertEqual(cm.exception.kind, "slots")
            self.assertLess(time.time() - t0, 2.0)
            self.assertEqual(wagami._STATE["clip_errs"], 0)                    # not Wagami's failure
        finally:
            for _ in range(held):
                wagami._FILE_SEM.release()
        self.assertEqual(held, 6)                                              # WAGAMI_FILES: 6 (3 before 10-21)

    def test_the_keys_caps_bound_the_calls(self):
        self.fake.caps = {"per_min": 60, "max_concurrent": 2, "daily_downloads": 20, "max_seconds": 180}
        wagami.clip("abcdefghijk", 1.0, 5.0, self.tmp / "c.mp4")             # a clip reads the caps (free)
        self.assertIs(wagami._sem(), wagami._SEMS[2])                          # 2 calls at once, not 4
        self.assertEqual(wagami.clip_max_s(), 60.0)
        self.fake.caps = dict(self.fake.caps, max_seconds=45)
        wagami.caps(refresh=True)
        self.assertEqual(wagami.clip_max_s(), 45.0)


class FilesOnlyTest(LinksBase):
    def setUp(self):
        super().setUp()
        self.fake.files_only = True

    def test_files_only_falls_back_to_the_file_flow_and_trims_the_preroll(self):
        self.fake.file_states = [{"status": "queued", "poll_after_s": 1}, {"status": "preparing", "poll_after_s": 1},
                                 {"status": "ready"}]
        info = {}
        t0 = time.time()
        out = wagami.clip("abcdefghijk", 7.0, 13.0, self.tmp / "c.mp4", info=info)
        self.assertGreaterEqual(time.time() - t0, 1.8)                         # the server's poll_after_s
        self.assertEqual([("delivery" in o) for o in self.fake.orders], [True, False])
        self.assertEqual(info["how"], "files_trimmed")                         # 7.0 s file (from the 6.0 keyframe)
        self.assertAlmostEqual(info["trimmed_s"], 1.0, delta=0.05)
        self.assertLess(abs(wagami._probe(out)[2] - 6.0), 0.12)
        self.assertLessEqual(abs(_frame_at(out, self.src, 7.0)), 1)            # the shot no longer starts early
        self.assertEqual(self.fake.deletes, ["f_0001"])                       # deleted once fetched
        # the next clip skips the links ask while files_only lasts
        wagami.clip("abcdefghijk", 15.0, 19.0, self.tmp / "d.mp4")
        self.assertEqual([("delivery" in o) for o in self.fake.orders], [True, False, False])

    def test_a_busy_file_is_ordered_once_more(self):
        self.fake.file_states = [{"status": "failed", "class": "busy", "error": "media busy"}]
        with self.assertRaises(wagami.WagamiError) as cm:
            wagami.clip("abcdefghijk", 7.0, 11.0, self.tmp / "c.mp4")
        self.assertEqual(cm.exception.kind, "busy")
        self.assertEqual(len(self.fake.orders), 3)                             # links ask, the order, once more

    def test_a_file_not_ready_in_time_is_kept_for_the_next_ask(self):
        os.environ["WAGAMI_CLIP_WAIT_S"] = "2"
        self.fake.file_states = [{"status": "preparing", "poll_after_s": 1}]
        with self.assertRaises(wagami.WagamiError) as cm:
            wagami.clip("abcdefghijk", 7.0, 11.0, self.tmp / "c.mp4")
        self.assertEqual(cm.exception.kind, "busy")
        self.assertEqual(self.fake.deletes, [])                                # Zavy: never delete a clip still wanted
        self.fake.file_states = [{"status": "preparing", "poll_after_s": 1}, {"status": "ready"}]
        self.fake.polls.clear()
        os.environ["WAGAMI_CLIP_WAIT_S"] = "30"
        out = wagami.clip("abcdefghijk", 7.0, 11.0, self.tmp / "c.mp4")
        self.assertTrue(out.exists())
        self.assertEqual(sum(1 for o in self.fake.orders if "delivery" not in o), 1)   # the same file, not a new order
        self.assertEqual(set(self.fake.polls), {"f_0001"})

    def test_a_long_media_queue_goes_to_ytdlp_without_an_order(self):
        self.fake.queue_wait = 300
        with self.assertRaises(wagami.WagamiError) as cm:
            wagami.clip("abcdefghijk", 7.0, 11.0, self.tmp / "c.mp4")
        self.assertEqual(cm.exception.kind, "busy")
        self.assertEqual(sum(1 for o in self.fake.orders if "delivery" not in o), 0)


class YoutubeTest(LinksBase):
    def test_wagami_clip_feeds_the_cut_path(self):
        sec = self.tmp / "sections" / "abcdefghijk_5.8_12.2.mp4"
        self.assertTrue(yt._wagami_clip("abcdefghijk", 5.8, 12.2, sec))
        self.assertLess(abs(yt._probe(sec)[2] - 6.4), 0.12)
        self.assertTrue(yt._wagami_clip("abcdefghijk", 14.0, 19.0, self.tmp / "sections" / "s2.mp4"))
        self.assertEqual((yt._WCOUNT["clips"], yt._WCOUNT["clips_links_reused"]), (2, 1))
        self.assertEqual(self.fake.orders[0]["height"], 1080)
        self.assertFalse(self.events("wagami_clip_failed"))

    def test_the_floor_still_refuses(self):
        sec = self.tmp / "sections" / "x.mp4"
        self.assertFalse(yt._wagami_clip("abcdefghijk", 5.0, 9.0, sec, floor=720))   # a 180p source
        self.assertFalse(sec.exists())
        self.assertIn("under the 720p floor", self.events("wagami_clip_refused")[0]["why"])

    def test_clips_off_never_asks(self):
        os.environ["WAGAMI_CLIPS"] = "0"
        self.assertFalse(yt._wagami_clip("abcdefghijk", 5.0, 9.0, self.tmp / "x.mp4"))
        self.assertEqual(self.fake.orders, [])

    def test_the_whole_cut_path_takes_a_section_from_a_link(self):
        # cut_clip end to end (scene cuts, window, the clip's own encode) on the stream-copied section — and no yt-dlp
        os.environ.update(FRONTIER_FAST_STORY_CACHE="0", FRONTIER_FAST_NEG_CACHE="0")
        work = self.tmp / "work"
        dest = work / "clip.mp4"
        dest.parent.mkdir(parents=True)
        with mock.patch.object(yt, "ytdlp", side_effect=AssertionError("yt-dlp asked")):
            got = yt.cut_clip("abcdefghijk", 9.0, 13.0, dest, work)
        self.assertGreater(got, 2.0)
        w, h, d = yt._probe(dest)
        self.assertEqual((w, h), (1920, 1080))
        self.assertLess(abs(d - got), 0.1)
        self.assertFalse(list((work / "sections").glob("*")))                  # the section is gone once cut
        self.assertEqual(len(self.fake.orders), 1)


class DownloadAudioTest(LinksBase):
    def test_download_joins_picture_and_sound_from_links(self):
        out = wagami.download("abcdefghijk", self.tmp / "whole.mp4", height=720)
        kinds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(kinds), ["audio", "video"])
        self.assertEqual(self.fake.orders[-1]["delivery"], "links")
        self.assertEqual(self.fake.orders[-1]["height"], 720)

    def test_audio_whole_and_a_range(self):
        whole = wagami.audio("abcdefghijk", self.tmp / "a.m4a")
        self.assertLess(abs(wagami._probe(whole)[2] - SRC_S), 0.2)
        part = wagami.audio("abcdefghijk", self.tmp / "b.m4a", start=4.0, end=9.0)
        self.assertLess(abs(wagami._probe(part)[2] - 5.0), 0.1)
        self.assertTrue(all(o["delivery"] == "links" for o in self.fake.orders))

    def test_a_dropped_download_resumes_with_a_range(self):
        self.fake.media_mode, self.fake.stall_s, self.fake.stall_any = "stall_once", 3.0, True
        self.fake.stall_at = int(self.src.stat().st_size * 0.5)
        out = wagami.download("abcdefghijk", self.tmp / "whole.mp4", audio=False)
        self.assertEqual(out.stat().st_size, self.src.stat().st_size)
        self.assertEqual(out.read_bytes(), self.src.read_bytes())          # byte for byte, the stall seamed over
        # resumed from the last whole piece it had (requests drops a half-read 1 MB chunk), not from byte 0
        resumed = [int(r[6:-1]) for _, r, _ in self.fake.media if r.startswith("bytes=") and r.endswith("-")]
        self.assertTrue(resumed and 0 < resumed[-1] <= self.fake.stall_at)
        self.assertTrue(self.events("wagami_resume"))


if __name__ == "__main__":
    unittest.main()
