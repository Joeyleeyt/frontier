"""runner.py — directs the films (helper only, as the user `mystery`; fly/entrypoint.sh starts it beside the app).

    python -u mysteryweb/runner.py

One film at a time: a copy of the engine for this film, then Claude Code as its director, in two sittings of the same
session — the facts and the script (then the page waits for a person to approve them), and after the approval the voice,
the footage, the build, the render and the checks. A note on a finished film opens the session again. A machine that
switched off half way goes on where the session stopped. Standard library only: it shares no code and no key with the
app; its environment holds Claude's sign-in and nothing else.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths as P                                                                                # noqa: E402

KIT = Path(__file__).resolve().parent / "kit"
MODEL = os.environ.get("MYSTERY_MODEL") or "claude-opus-5-6"
TRIES = 5                          # how often a sitting that stopped early is asked to go on
LIMIT_RETRY_S = 20 * 60
SITTING_MAX_S = 9 * 3600           # a sitting longer than this is stuck
SITTING_S_PER_MIN = 15 * 60        # ...or, for a Movie film as long as its whole script, 15 minutes per minute of film
SCRIPT_KEPT = 0.9                  # Movie mode: the narration keeps at least this share of the given script's words
KEEP_SOURCES_DAYS = 5              # then a finished film's clips go (gigabytes); the film and its notes stay
MIN_FREE_GB = 12
MOVIE_ONLY = ("MOVIE.md", "shots.py")          # Movie mode's page and check: a normal film never sees them
TOOLS = "Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,TodoWrite"
LIMIT = re.compile(r"(usage|session|weekly|5-hour|opus)\s+limit|limit (reached|will reset)|hit your .{0,24}limit"
                   r"|out of (extra )?usage", re.I)
SKIP = ["/research/*", "/run/", "/sample/topics/out/*", "/hf", "/hf2", "/hfh", "/.venv", "/BUSY", "/setup.log",
        "/identity", "/identity_*", "__pycache__/", "/.env", "/.claude", "/sample/topics/vo/*.mp3"]


def say(m: str) -> None:
    print(f"  mystery: {m}", flush=True)


class Film:
    def __init__(self, jid: str):
        self.id = jid
        self.inp, self.work, self.drop = (P.SITE / k / jid for k in ("in", "work", "drop"))
        self.ws = self.work / "ws"
        self.job = P.read(self.inp / "job.json") or {}
        self.movie = self.job.get("mode") == "movie"
        self.whole = self.movie and self.job.get("length") == "script"      # no length picked: the whole script is the film
        self.max_s = max(SITTING_MAX_S, float(self.job.get("minutes") or 0) * SITTING_S_PER_MIN) if self.whole else SITTING_MAX_S
        self.s = P.state(jid)
        self.lock = threading.RLock()
        self.proc = None

    def save(self, **kw) -> None:
        with self.lock:
            self.s.update(kw, updated=int(time.time()))
            P.write(self.work / "state.json", self.s)

    def log(self, text: str, kind: str = "say") -> None:
        text = re.sub(r"\s+", " ", str(text)).strip()
        if text:
            with self.lock:
                rows = self.s.setdefault("log", [])
                rows.append({"t": int(time.time()), "k": kind, "x": text[:600]})
                del rows[:-250]
                self.save()

    # ── what the page asked meanwhile ──
    def commands(self) -> list:
        seen = set(self.s.get("seen") or [])
        out = []
        try:
            files = sorted((self.inp / "cmd").glob("*.json"))
        except OSError:
            return []
        for f in files:
            if f.name not in seen:
                c = P.read(f)
                if isinstance(c, dict):
                    out.append((f.name, c))
        return out

    def seen(self, name: str) -> None:
        with self.lock:
            self.s.setdefault("seen", []).append(name)
            self.save()

    def cancelled(self) -> bool:
        return any(c.get("kind") in ("cancel", "delete") for _, c in self.commands())

    # ── the engine's copy for this film ──
    def prepare(self) -> None:
        if (self.ws / ".ready").exists():
            return
        self.log("Preparing the engine for this film", "sys")
        self.ws.mkdir(parents=True, exist_ok=True)
        cmd = ["rsync", "-rlt", "--chmod=Du+rwx,Fu+rw"]
        for s in SKIP:
            cmd += ["--exclude", s]
        subprocess.run(cmd + [f"{P.ENGINE}/", f"{self.ws}/"], check=True, timeout=600)
        for n in (".venv", "hf", "hf2", "hfh"):
            if (P.ENGINE / n).exists() and not (self.ws / n).exists():
                (self.ws / n).symlink_to(P.ENGINE / n)
        for d in ("research", "sample/topics/out/qc", "sample/topics/vo", "site/stills"):
            (self.ws / d).mkdir(parents=True, exist_ok=True)
        ident = re.sub(r"[^a-z0-9_-]", "", str(self.job.get("identity") or ""))
        for root in (P.ENGINE, P.SITE / "work" / "_identities"):
            if ident and (root / f"identity_{ident}" / "identity.json").exists():
                shutil.copytree(root / f"identity_{ident}", self.ws / "identity", dirs_exist_ok=True)
                break
        led = P.SITE / "work" / "_ledger.jsonl"                 # the films made on this page, on top of the engine's own
        if led.exists():
            with open(self.ws / "engine/ledger.jsonl", "a", encoding="utf-8") as f:
                f.write(led.read_text(encoding="utf-8"))
        shutil.copytree(KIT, self.ws / "site", dirs_exist_ok=True,
                        ignore=None if self.movie else shutil.ignore_patterns(*MOVIE_ONLY))
        if self.movie:                                           # the brief with Movie mode's own page behind it
            with open(self.ws / "site/ONLINE.md", "a", encoding="utf-8") as f:
                f.write("\n\n" + (KIT / "MOVIE.md").read_text(encoding="utf-8"))
        (self.ws / "site/script_given.txt").write_text(str(self.job.get("script") or ""), encoding="utf-8")
        P.write(self.ws / "site/order.json", {k: self.job.get(k) for k in
                                              ("title", "minutes", "identity", "voice", "voice_id", "look", "notes") +
                                              (("mode",) if self.movie else ()) + (("length",) if self.whole else ())})
        (self.ws / ".ready").write_text("1")

    def env(self) -> dict:
        keep = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "CLAUDE_CODE_OAUTH_TOKEN", "DISABLE_AUTOUPDATER",
                                           "PLAYWRIGHT_BROWSERS_PATH") if os.environ.get(k)}
        keep.update(MYSTERY=str(self.ws), MYSTERY_REQ=str(self.work / "req"), MYSTERY_DROP=str(self.drop),
                    MYSTERY_STATE=str(self.work / "step.json"), HF_HOME=str(self.ws / "hfh"), HF_HUB_OFFLINE="1",
                    PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
                    U2NET_HOME=str(P.SITE / "work" / "_models"), TMPDIR=str(self.work / "tmp"),
                    BASH_DEFAULT_TIMEOUT_MS="900000", BASH_MAX_TIMEOUT_MS="5400000",
                    CLAUDE_CODE_SUBPROCESS_ENV_SCRUB="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        return keep

    def sandbox(self) -> Path:
        """Claude Code's own sandbox (bubblewrap + socat, Dockerfile.fly): what the director runs reaches the web and
        writes in this film's folder, nothing else, and never sees Claude's sign-in (…_ENV_SCRUB above). The file is
        outside the folder it may write in."""
        f = Path(os.environ.get("HOME") or P.SITE / "work/_home") / f"sandbox-{self.id}.json"
        P.write(f, {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                                "filesystem": {"allowWrite": [str(self.work), "/tmp"]},
                                "network": {"allowedDomains": ["*"]}}})
        return f

    # ── one call of the director ──
    def ask(self, prompt: str) -> str:
        """'' when the call ended by itself, else 'limit', 'cancel', 'stuck' or 'error: …'."""
        for d in ("req", "tmp"):
            (self.work / d).mkdir(parents=True, exist_ok=True)
        sess = self.s.get("session")
        cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--model", MODEL, "--strict-mcp-config",
               "--settings", str(self.sandbox()), "--allowedTools", TOOLS, "--disallowedTools", "Task,Agent",
               "--append-system-prompt-file", str(self.ws / "site/ONLINE.md")]
        if sess:
            cmd += ["--resume", sess]
        else:
            sess = str(uuid.uuid4())
            cmd += ["--session-id", sess]
        err = open(self.work / "claude.err", "ab")
        self.proc = p = subprocess.Popen(cmd, cwd=self.ws, env=self.env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=err, start_new_session=True)
        end = {"how": ""}
        started = time.time()

        def watch():
            while p.poll() is None:
                time.sleep(3)
                self.step()
                if self.cancelled():
                    end["how"] = "cancel"
                elif time.time() - started > self.max_s:
                    end["how"] = "stuck"
                if end["how"]:
                    self.kill()
                    return
        threading.Thread(target=watch, daemon=True).start()
        try:
            p.stdin.write(prompt.encode("utf-8"))
            p.stdin.close()
        except OSError:
            pass
        result = None
        for raw in p.stdout:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            if e.get("type") == "system" and e.get("subtype") == "init" and self.s.get("session") != sess:
                self.save(session=sess)
            elif e.get("type") == "assistant":
                for b in (e.get("message") or {}).get("content") or []:
                    if b.get("type") == "text":
                        self.log(b.get("text"))
            elif e.get("type") == "rate_limit_event":
                i = e.get("rate_limit_info") or {}
                if i.get("status") == "rejected":
                    self.save(limit_until=int(i.get("resetsAt") or 0))
                    end["how"] = end["how"] or "limit"
            elif e.get("type") == "result":
                result = e
        p.wait()
        err.close()
        self.step()
        if result:                                               # a resumed session reports the whole session so far
            self.save(cost=round(max(float(self.s.get("cost") or 0), float(result.get("total_cost_usd") or 0)), 2),
                      turns=int(self.s.get("turns") or 0) + int(result.get("num_turns") or 0))
        if end["how"] == "cancel" or self.cancelled():
            return "cancel"
        if end["how"] == "stuck":
            return "stuck"
        text = str((result or {}).get("result") or "")
        if (end["how"] == "limit" and (not result or result.get("is_error"))) or \
                ((not result or result.get("is_error")) and LIMIT.search(text)):
            return "limit"
        if result and not result.get("is_error"):
            return ""
        try:
            tail = (self.work / "claude.err").read_text(encoding="utf-8", errors="replace").strip()[-300:]
        except OSError:
            tail = ""
        if "No conversation found" in tail + text:
            self.save(session=None)
        return "error: " + (text or tail or f"Claude ended with code {p.returncode}")[:400]

    def step(self) -> None:
        d = P.read(self.work / "step.json")
        if isinstance(d, dict) and d.get("n") != self.s.get("step_n"):
            self.save(step=max(0, min(len(P.STEPS) - 1, int(d.get("step") or 1) - 1)), step_text=str(d.get("text") or "")[:240],
                      step_n=d.get("n"))

    def kill(self) -> None:
        """The director and whatever it started (a render keeps running in a group of its own)."""
        p = self.proc
        if p is None:
            return
        pids = {p.pid}
        me, mine = os.getpid(), str(self.work).encode()
        for q in Path("/proc").iterdir():
            if q.name.isdigit() and int(q.name) != me:
                try:
                    if os.stat(q).st_uid == os.getuid() and (os.readlink(q / "cwd").encode().startswith(mine)
                                                             or mine in (q / "cmdline").read_bytes()):
                        pids.add(int(q.name))
                except OSError:
                    pass
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for i in pids:
                try:
                    os.kill(i, sig)
                except OSError:
                    pass
            time.sleep(3 if sig == signal.SIGTERM else 0)

    # ── a sitting: ask until its paper is there ──
    def sit(self, prompt: str, done) -> str:
        """'' when done() is happy, else what stopped it."""
        ask, bad = prompt, 0
        while True:
            how = self.ask(ask)
            if how in ("cancel", "stuck"):
                return how
            if how == "limit":
                self.save(state="limit", was=self.s.get("state"), limit_since=int(time.time()))
                self.log("Claude's usage limit is reached. The film waits and goes on by itself.", "sys")
                until = max(time.time() + LIMIT_RETRY_S, min(float(self.s.get("limit_until") or 0) + 60, time.time() + 8 * 86400))
                while time.time() < until:
                    time.sleep(5)
                    if self.cancelled():
                        return "cancel"
                    if any(c.get("kind") == "continue" for _, c in self.commands()):
                        for n, c in self.commands():
                            if c.get("kind") == "continue":
                                self.seen(n)
                        break
                self.save(state=self.s.get("was") or "building", limit_until=0)
                ask = "Claude's usage limit stopped you. Go on where you were." if self.s.get("session") else prompt
                continue
            why = done()
            if not why:
                return ""
            bad += 1
            if bad > TRIES:
                return how or why
            if how:
                time.sleep(30 * bad)
            self.log(f"Going on ({how or why})"[:300], "sys")
            ask = (f"You are not finished: {why} Look at what is already in the workspace and go on from there to the end "
                   f"of this sitting.") if self.s.get("session") else prompt

    def review_there(self) -> str:
        r = P.read(self.ws / "site/review.json", self.ws)
        if not isinstance(r, dict) or not str(r.get("script") or "").strip():
            return "site/review.json with the script is not there."
        # the engine's own story check, run here and from the engine itself: a script nobody checked is never shown
        film = str(r.get("film") or "")
        vo = self.ws / "sample/topics/vo"
        if not re.match(r"^[a-z0-9_]{2,30}$", film) or not (vo / f"{film}_script.txt").exists() or \
                not (vo / f"{film}_story.json").exists():
            return ("site/review.json needs \"film\" (the short name), and sample/topics/vo/<film>_script.txt (the whole narration) "
                    "and <film>_story.json have to be there.")
        try:
            q = subprocess.run([str(P.ENGINE / ".venv/bin/python"), str(P.ENGINE / "tools/research/storycheck.py"),
                                str(vo / f"{film}_script.txt"), "--plan", str(vo / f"{film}_story.json")], cwd="/",
                               capture_output=True, text=True, timeout=180, env={"PATH": os.environ.get("PATH", ""), "HOME": "/tmp"})
        except (OSError, subprocess.SubprocessError) as e:
            say(f"story check did not run — {e}")
            return ""
        if q.returncode:
            return "tools/research/storycheck.py does not say clear on this script and plan: " + (q.stdout + q.stderr)[-500:]
        return self.script_whole(vo / f"{film}_script.txt") if self.whole else ""

    def given_words(self) -> int:
        return len(str(self.job.get("script") or "").split())

    def script_whole(self, f: Path) -> str:
        """Movie mode without a length: the narration is the person's whole script, never cut down to a length."""
        got = len(re.sub(r"\[CLIP:[^\]]*\]", " ", f.read_text(encoding="utf-8", errors="replace")).split())
        want = self.given_words()
        if got < want * SCRIPT_KEPT:
            return (f"the narration has {got} words and the given script {want}: this Movie film has no length, it reads the "
                    "WHOLE given script (MOVIE.md, Length). Put back what was cut; change only what is wrong.")
        return ""

    def film_there(self) -> str:
        r = P.read(self.ws / "site/done.json", self.ws)
        if not isinstance(r, dict) or not r.get("film"):
            return "site/done.json is not there."
        f = P.inside(self.ws / str(r["film"]), self.ws)
        if f is None:
            return "the film named in site/done.json does not exist."
        try:
            q = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                                           "-of", "json", str(f)], capture_output=True, text=True, timeout=120).stdout)
            kinds = {x.get("codec_type") for x in q.get("streams") or []}
            dur = float(q["format"]["duration"])
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return "the film named in site/done.json cannot be played."
        if not {"video", "audio"} <= kinds:
            return "the film has no " + ("sound." if "audio" not in kinds else "picture.")
        want = self.given_words() / 2.6 if self.whole else float(self.job.get("minutes") or 1) * 60
        if dur < want * 0.5:
            return f"the film is only {dur:.0f} seconds long, about {want:.0f} were asked for."
        return self.row_kept(f) if self.movie else ""

    def row_kept(self, film: Path) -> str:
        """Movie mode: clip, still, clip, clip, still, still, clip, still, no clip over 4 seconds (kit/shots.py, run from
        the engine's side: a film nobody checked is never shown)."""
        lst = P.inside(self.ws / "site/shots.json", self.ws)
        if lst is None:
            return "site/shots.json (every shot of the film, see Movie mode) is not there."
        try:
            q = subprocess.run([str(P.ENGINE / ".venv/bin/python"), str(KIT / "shots.py"), str(film), "--list", str(lst), "--no-sheet"],
                               cwd="/", capture_output=True, text=True, timeout=900, env={"PATH": os.environ.get("PATH", ""), "HOME": "/tmp"})
        except (OSError, subprocess.SubprocessError) as e:
            return f"the check of the shots did not run ({type(e).__name__})."
        return "" if q.returncode == 0 else ("site/shots.py does not say CLEAR (Movie mode: the row of clips and stills, no clip over 4 "
                                             "seconds): " + (q.stdout + q.stderr)[-900:])

    def publish(self) -> None:
        r = P.read(self.ws / "site/done.json", self.ws) or {}
        out = self.work / "out"
        out.mkdir(exist_ok=True)
        shutil.copy2(P.inside(self.ws / str(r["film"]), self.ws), out / ".film.mp4")
        os.replace(out / ".film.mp4", out / "film.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "4", "-i", str(out / "film.mp4"), "-frames:v", "1", "-vf",
                        "scale=960:-2", str(out / "poster.jpg")], timeout=120, check=False)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(out / "film.mp4")], capture_output=True, text=True, timeout=60).stdout or 0)
        # a new channel look is kept under the film's name of it, the ledger remembers the film for the next one
        new = re.sub(r"[^a-z0-9]+", "_", str(self.job.get("identity_new") or "").lower()).strip("_")[:40]
        if new and (self.ws / "identity/identity.json").exists():
            shutil.copytree(self.ws / "identity", P.SITE / "work" / "_identities" / f"identity_{new}", dirs_exist_ok=True)
        try:
            last = [ln for ln in (self.ws / "engine/ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()][-1]
            old = P.SITE / "work" / "_ledger.jsonl"
            base = (P.ENGINE / "engine/ledger.jsonl").read_text(encoding="utf-8")
            have = old.read_text(encoding="utf-8") if old.exists() else ""
            if last not in have and last not in base and isinstance(json.loads(last), dict):
                with open(old, "a", encoding="utf-8") as f:
                    f.write(last + "\n")
        except (OSError, ValueError, IndexError):
            pass
        self.save(state="done", finished=int(time.time()), duration=round(dur, 1), size=(out / "film.mp4").stat().st_size,
                  version=int(self.s.get("version") or 0) + 1, step=len(P.STEPS) - 1, error=None)
        self.log("The film is finished", "sys")

    # ── the film's life ──
    def run(self) -> None:
        """One go: from where the film is to the next place where it waits for a person, or its end."""
        st = self.s.get("state") or "queued"
        note = None
        if st in ("review", "done", "failed"):
            for name, c in self.commands():
                note = note or (name, c)
        kind = (note or ("", {}))[1].get("kind")
        text = str((note or ("", {}))[1].get("text") or "").strip()[:6000]
        try:
            free = shutil.disk_usage(P.SITE).free / 1e9
            if free < MIN_FREE_GB:
                raise RuntimeError(f"the server's disk is nearly full ({free:.0f} GB free): delete old films first")
            self.prepare()
            if st in ("queued", "writing") or (st == "review" and kind == "change") or \
                    (st == "failed" and not self.s.get("approved")):
                if note:
                    self.seen(note[0])
                self.save(state="writing", step=self.s.get("step") if st == "writing" else 0, error=None,
                          started=self.s.get("started") or int(time.time()))
                if kind == "change":
                    (self.ws / "site/review.json").unlink(missing_ok=True)
                    ask = f"Sitting 1 again. The person who ordered the film read your facts and script and asks for this change:\n\n{text}\n\nChange it, run storycheck again, and write site/review.json again."
                elif self.s.get("session"):
                    ask = "Go on with sitting 1 where you stopped."
                else:
                    ask = ("Sitting 1: the facts and the script. The order is in site/order.json, the script the person gave "
                           "(it may be empty: then the title is all there is) in site/script_given.txt. Follow the online brief.")
                how = self.sit(ask, self.review_there)
                if not how:
                    self.save(state="review", step=1)
                    self.log("The script is ready to read", "sys")
            elif st == "building" or (st == "review" and kind == "approve") or st == "failed" or \
                    (st == "done" and kind == "change"):
                if note:
                    self.seen(note[0])
                again = bool(self.s.get("version")) and (st == "done" or self.s.get("fixing"))
                self.save(state="building", approved=True, error=None, fixing=again, step=5 if again else max(2, int(self.s.get("step") or 0)))
                if st == "done":
                    (self.ws / "site/done.json").unlink(missing_ok=True)
                    (self.ws / "site/shots.json").unlink(missing_ok=True)
                    ask = f"The person watched the finished film and asks for this:\n\n{text}\n\nTake the note as narrowly as it was said, render only the seconds that change (--range), join, run the checks of sitting 2 again and write site/done.json again."
                elif st == "review":
                    ask = "Sitting 2: the script is approved" + (f", with this note: {text}" if text else "") + \
                          ". Make the film: voice, footage, look, build, stills, render, checks, site/done.json. Follow the online brief."
                else:
                    ask = "Go on with the film where you stopped, to the end of the sitting."
                how = self.sit(ask, self.film_there)
                if not how:
                    self.publish()
                    self.save(fixing=False)
            else:
                return
            if how == "cancel":
                return
            if how:
                self.save(state="failed", error={"stuck": f"The film took longer than {self.max_s / 3600:.0f} hours and was stopped."}.get(how, how)[:400])
                self.log(f"Stopped: {self.s['error']}", "sys")
        except Exception as e:                                                       # noqa: BLE001 - the next film goes on
            self.save(state="failed", error=f"{type(e).__name__}: {str(e)[:300]}")
            say(f"{self.id} failed: {e}")


def wants(jid: str):
    """The order a film stands in the line, or None when it has nothing to do."""
    f = Film(jid)
    st = f.s.get("state") or "queued"
    cmds = {c.get("kind") for _, c in f.commands()}
    if cmds & {"cancel", "delete"}:
        return None
    if st in ("building", "limit"):
        return (0, jid)
    if st == "writing":
        return (1, jid)
    if st == "review" and "approve" in cmds:
        return (2, jid)
    if st in ("review", "done") and "change" in cmds:
        return (3, jid)
    if st == "failed" and "continue" in cmds:
        return (3, jid)
    return (4, jid) if st == "queued" else None


def housekeeping() -> None:
    for d in (P.SITE / "work").iterdir():
        if not P.ok_id(d.name):
            continue
        f = Film(d.name)
        if not (P.SITE / "in" / d.name / "job.json").exists() or \
                any(c.get("kind") == "delete" for _, c in f.commands()):
            shutil.rmtree(d, ignore_errors=True)
            say(f"{d.name} deleted")
            continue
        for name, c in f.commands():
            if c.get("kind") == "cancel":
                f.seen(name)
                if f.s.get("state") != "done":
                    f.save(state="cancelled")
        end = f.s.get("finished") or f.s.get("updated") or 0
        if f.s.get("state") in ("done", "failed", "cancelled") and f.ws.exists() and time.time() - end > KEEP_SOURCES_DAYS * 86400:
            shutil.rmtree(f.ws, ignore_errors=True)
            f.save(closed=True)


def main() -> None:
    os.umask(0o022)
    (P.SITE / "work").mkdir(parents=True, exist_ok=True)
    say(f"the director is here ({MODEL})")
    for j in P.jobs():                                           # a film that waited for the limit when the machine went off
        f = Film(j)
        if f.s.get("state") == "limit":
            f.save(state=f.s.get("was") or "building")
    while True:
        try:
            housekeeping()
            line = sorted(w for w in (wants(j) for j in P.jobs()) if w)
            if line:
                f = Film(line[0][1])
                say(f"{f.id}: {f.s.get('state') or 'queued'} — {str(f.job.get('title'))[:80]}")
                f.run()
                continue
        except Exception as e:                                                       # noqa: BLE001
            say(f"round skipped — {type(e).__name__}: {str(e)[:200]}")
        time.sleep(4)


if __name__ == "__main__":
    main()
