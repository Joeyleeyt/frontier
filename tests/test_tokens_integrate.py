"""Token diet, INTEGRATOR (2026-10-12): the packages work together, end to end, with a FAKE `claude` binary.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_integrate -v

Part 1 (POSIX only) starts a child process per case — a fresh Python importing make_video, a one-line `claude`-script
first on PATH that writes its argv / environment / stdin to a file and answers like the CLI does — so the real code path
(claude() -> lane -> _claude_code_try -> subprocess) is what is checked, not a mock of it:
- a pick on Claude Code 2.1.282 (the version on Robin's Mac): --output-format json, MAX_THINKING_TOKENS=0, no prompt
  cache (one-off prompt), an output cap, the API key stripped, the model as asked, and no flag Claude Code 2.1.282 does
  not list in its own `claude --help` (the list below was read from the real CLI's --help, which makes no request) —
  nothing the older CLI lacks (--json-schema is held back below 2.1.290, Haiku 5.5 below 2.1.293);
- script / outline and an unnamed call keep today's settings;
- FRONTIER_TOKEN_DIET=0 gives the old argv, stdin and environment BYTE FOR BYTE: against fixed expectations and — when
  this folder is a git checkout that has the base commit — against the unchanged base tree's make_video, text and picture;
- "You've hit your session limit · resets 3:45pm": the call WAITS (simulated clock, 1 h 45 min), asks again, goes on, and
  never reaches the paid API although a key is set; a weekly limit days away is not waited for (and not paid for);
  CLAUDE_FALLBACK=pay_on_limit and FRONTIER_TOKEN_DIET=0 do hand it to the API, as before.
Part 2 (in this process) proves the hooks the integrator wired: the top-up / wide pick / footjudge's second look / photo
views / director stretches ask the token saver and the budget, the saver publishes only what is wired, the Studio words
a spend limit, timeline calls a person waits on do not wait for a limit, a pod's Claude files come home, folio reads the
verbose array form.

Safe by construction: no real Claude, no API, no network (proxies point at 127.0.0.1:9, requests is replaced in the
child), no ffmpeg, no browser. Scratch lives in TOKENS_TEST_TMP (else the system temp folder) and is removed.
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
POSIX = os.name == "posix"
_OWN_SCRATCH = not os.environ.get("TOKENS_TEST_TMP")
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_integrate_")) / "integ"
_SCRATCH.mkdir(parents=True, exist_ok=True)
BASE_REF = os.environ.get("FRONTIER_TEST_BASE_REF", "e9ea96b")

# every option `claude --help` listed on Claude Code 2.1.282 (read 2026-10-12; --help makes no request), camel-case
# names included; the two print-mode options the CLI reference documents but its help hides are added
KNOWN_FLAGS_2_1_282 = set("""--add-dir --agent --agents --all --allow-dangerously-skip-permissions --allowed --allowed-tools
--allowedTools --append-system-prompt --autocompact --ax-screen-reader --background --bare --betas --bg --brief --chrome
--cloud --continue --dangerously-skip-permissions --debug --debug-file --disable-slash-commands --disallowed
--disallowed-tools --disallowedTools --effort --environment --exclude-dynamic-system-prompt-sections --fallback-model
--file --fork-session --forward-subagent-text --from-pr --help --ide --include-hook-events --include-partial-messages
--input-format --json-schema --max-budget-usd --mcp-config --model --name --no-chrome --no-session-persistence
--output-format --permission-mode --permission-prompt-tool --permission-prompts --plugin-dir --plugin-url --print
--prompt-suggestions --remote-control --replay-user-messages --restricted --resume --safe-mode --session-id
--setting-sources --settings --strict-mcp-config --system-prompt --system-prompt-snapshot --teleport --tmux --tools
--verbose --version --worktree --max-turns --system-prompt-file""".split())
# what a plain pick on 2.1.282 must NOT carry: held back by version (json-schema 2.1.290), by policy (effort is an A/B
# lever; fallback / caps belong to callers that ask), or file-based system prompts (long prompts only)
NOT_ON_A_PLAIN_PICK = ("--json-schema", "--effort", "--fallback-model", "--max-turns", "--max-budget-usd",
                       "--system-prompt-file", "--input-format", "--bare", "--append-system-prompt")
POLICY_KEYS = ("MAX_THINKING_TOKENS", "DISABLE_PROMPT_CACHING", "FORCE_PROMPT_CACHING_5M",
               "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_EFFORT_LEVEL")

FAKE_CLAUDE = '''#!%(py)s
"""A fake `claude`: logs argv / env / stdin to FAKE_CLAUDE_LOG, answers by the file FAKE_CLAUDE_MODE."""
import json
import os
import sys

argv = sys.argv[1:]
if argv[:1] == ["--version"]:
    print(os.environ.get("FAKE_CLAUDE_VERSION", "2.1.282") + " (Claude Code)")
    sys.exit(0)
if argv[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))
    sys.exit(0)
stdin = sys.stdin.read()
with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": argv, "env": dict(os.environ), "stdin": stdin, "cwd": os.getcwd()}) + "\\n")
mode = "ok"
try:
    mode = open(os.environ["FAKE_CLAUDE_MODE"], encoding="utf-8").read().strip() or "ok"
except OSError:
    pass
fmt = argv[argv.index("--output-format") + 1] if "--output-format" in argv else "text"
if mode.startswith("limit:"):
    text, err, rc = mode[len("limit:"):], True, 1
else:
    text, err, rc = os.environ.get("FAKE_CLAUDE_ANSWER", "[1, 2, 3]"), False, 0
usage = {"input_tokens": 5800, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 90}
res = {"type": "result", "subtype": "error_during_execution" if err else "success", "is_error": err, "num_turns": 1,
       "result": text, "session_id": "s", "total_cost_usd": 0.012, "usage": usage,
       "modelUsage": {"claude-sonnet-5": {"inputTokens": 5800, "outputTokens": 90, "costUSD": 0.012}}}
if fmt == "json" and os.environ.get("FAKE_CLAUDE_ARRAY"):
    print(json.dumps([{"type": "system", "subtype": "init", "session_id": "s"}, res]))      # the user's `verbose` setting
elif fmt == "json":
    print(json.dumps(res))
elif fmt == "stream-json":
    print(json.dumps({"type": "system", "subtype": "init", "session_id": "s"}))
    print(json.dumps(res))
else:
    print(text)
sys.exit(rc)
'''

DRIVER = '''"""One Claude call through make_video, in a fresh process; the outcome is the last line, as JSON."""
import contextlib
import json
import os
import sys
import time

sys.path.insert(0, os.environ["DRIVER_ROOT"])
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
import make_video as mv

if os.environ.get("DRIVER_MODE"):
    open(os.environ["FAKE_CLAUDE_MODE"], "w", encoding="utf-8").write(os.environ["DRIVER_MODE"])
paid = []
try:
    import requests

    def _no_post(*a, **k):
        paid.append(str(a[:1]))
        raise RuntimeError("paid API call attempted")
    requests.post = _no_post
    requests.request = _no_post
    requests.Session.post = lambda self, *a, **k: _no_post(*a)
    requests.Session.request = lambda self, *a, **k: _no_post(*a)
except Exception:
    pass
clock = None
if os.environ.get("DRIVER_FAKE_CLOCK"):
    reset = float(os.environ.get("DRIVER_RESET_AT") or 0)
    clock = {"t": float(os.environ["DRIVER_FAKE_CLOCK"]), "sleeps": [], "seen": []}

    def _time():
        return clock["t"]

    def _sleep(s):
        clock["sleeps"].append(float(s))
        clock["t"] += max(0.0, float(s))
        if reset and clock["t"] >= reset:
            open(os.environ["FAKE_CLAUDE_MODE"], "w", encoding="utf-8").write("ok")
        jb = os.environ.get("DRIVER_JOB") or ""
        clock["seen"].append(bool(jb and os.path.exists(os.path.join(jb, "claude_limit.json"))))
    time.time, time.sleep = _time, _sleep

out = {"ok": False}
job = os.environ.get("DRIVER_JOB") or None
kind = os.environ.get("DRIVER_KIND", "pick")
try:
    from pathlib import Path
    cs = getattr(mv, "claude_step", None)
    step = cs(kind, job=Path(job)) if (cs and job) else (cs(kind) if cs else contextlib.nullcontext())
    with step:
        if os.environ.get("DRIVER_CALL") == "vision":
            r = mv.claude_vision("what is in the picture?", [os.environ["DRIVER_IMAGE"]], max_tokens=900)
        else:
            r = mv.claude("pick the clips", os.environ.get("DRIVER_MODEL", "claude-sonnet-5"), max_tokens=900)
    out.update(ok=True, result=r)
except SystemExit as e:
    out.update(exit=str(e)[:400])
except BaseException as e:
    out.update(error=type(e).__name__ + ": " + str(e)[:300])
out["paid"] = paid
if clock:
    out["sleeps"] = clock["sleeps"]
    out["limit_file_seen"] = clock["seen"]
print("\\nDRIVER_RESULT " + json.dumps(out))
'''

PNG_1X1 = __import__("base64").b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def _utc(y, mo, d, h, mi=0):
    import calendar
    return float(calendar.timegm((y, mo, d, h, mi, 0)))


_BIN = _SCRATCH / "bin"
_DRIVER = _SCRATCH / "driver.py"
_PIC = _SCRATCH / "pic.png"
_BASE_TREE = _SCRATCH / "base_tree"


def setUpModule():
    if not POSIX:
        return
    _BIN.mkdir(parents=True, exist_ok=True)
    exe = _BIN / "claude"
    exe.write_text(FAKE_CLAUDE % {"py": sys.executable}, encoding="utf-8")
    exe.chmod(0o755)
    _DRIVER.write_text(DRIVER, encoding="utf-8")
    _PIC.write_bytes(PNG_1X1)


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH.parent, ignore_errors=True)


def base_tree():
    """The unchanged base commit's .py files in a scratch folder (git archive), or None (no git / no such commit)."""
    if _BASE_TREE.exists():
        return _BASE_TREE
    try:
        git = subprocess.run(["git", "-C", str(ROOT), "archive", BASE_REF, "*.py"], capture_output=True, timeout=120)
        if git.returncode != 0 or not git.stdout:
            return None
        _BASE_TREE.mkdir(parents=True, exist_ok=True)
        tar = subprocess.run(["tar", "-x", "-C", str(_BASE_TREE)], input=git.stdout, capture_output=True, timeout=120)
        return _BASE_TREE if tar.returncode == 0 and (_BASE_TREE / "make_video.py").exists() else None
    except (OSError, subprocess.SubprocessError):
        return None


class Out:
    """What one child run left behind."""

    def __init__(self, work, proc):
        self.work, self.proc = work, proc
        m = re.findall(r"^DRIVER_RESULT (.*)$", proc.stdout or "", re.M)
        self.result = json.loads(m[-1]) if m else {"ok": False, "error": "no result", "tail": (proc.stdout or "")[-800:]
                                                    + (proc.stderr or "")[-800:]}
        p = work / "log.jsonl"
        self.calls = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] \
            if p.exists() else []

    @property
    def out(self):
        return self.proc.stdout or ""

    def policy_env(self, k=0):
        return {key: v for key, v in self.calls[k]["env"].items() if key in POLICY_KEYS}

    def flags(self, k=0):
        return [a for a in self.calls[k]["argv"] if a.startswith("--")]

    def after(self, flag, k=0):
        argv = self.calls[k]["argv"]
        return argv[argv.index(flag) + 1]

    def usage(self, job):
        p = Path(job) / "claude_usage.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def child(root, label, env=None, **opts):
    """One call in a fresh Python on `root`'s make_video, `claude` = the fake. opts: call ("text"/"vision"), kind, model,
    mode (the fake's first answer), clock (fake epoch), reset (epoch the limit lifts), job (folder), version (what
    `claude --version` says), array (the verbose JSON array form). Everything the child reads lives in
    _SCRATCH/<label>."""
    work = _SCRATCH / label
    shutil.rmtree(work, ignore_errors=True)
    for d in ("home", "cc", "out"):
        (work / d).mkdir(parents=True)
    # only the installed packages (never this tree or the base tree: a module the base lacks must not leak in from here)
    pypath = [p for p in sys.path if p and Path(p).is_dir() and ("site-packages" in p or "dist-packages" in p)]
    e = {"PATH": f"{_BIN}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(work / "home"), "TZ": "UTC",
         "PYTHONPATH": os.pathsep.join(pypath), "PYTHONWARNINGS": "ignore", "PYTHONDONTWRITEBYTECODE": "1",
         "DRIVER_ROOT": str(root), "FAKE_CLAUDE_LOG": str(work / "log.jsonl"), "FAKE_CLAUDE_MODE": str(work / "mode.txt"),
         "CC_CWD": str(work / "cc"), "FRONTIER_OUTPUT": str(work / "out"), "FRONTIER_CLAUDE_SLOT_DIR": str(work / "slots"),
         "FRONTIER_RENDER_LOCK": str(work / "heavy.lock"), "CLAUDE_PROVIDER": "claudecode",
         "ANTHROPIC_API_KEY": "sk-test-not-a-key", "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
         "DRIVER_KIND": opts.get("kind", "pick"), "DRIVER_CALL": opts.get("call", "text")}
    if opts.get("model"):
        e["DRIVER_MODEL"] = opts["model"]
    if opts.get("mode"):
        e["DRIVER_MODE"] = opts["mode"]
    if opts.get("clock"):
        e["DRIVER_FAKE_CLOCK"] = str(opts["clock"])
    if opts.get("reset"):
        e["DRIVER_RESET_AT"] = str(opts["reset"])
    if opts.get("job"):
        e["DRIVER_JOB"] = str(opts["job"])
    if opts.get("version"):
        e["FAKE_CLAUDE_VERSION"] = opts["version"]
    if opts.get("array"):
        e["FAKE_CLAUDE_ARRAY"] = "1"
    if opts.get("call") == "vision":
        e["DRIVER_IMAGE"] = str(_PIC)
    e.update(env or {})
    proc = subprocess.run([sys.executable, str(_DRIVER)], env=e, capture_output=True, text=True, timeout=300,
                          encoding="utf-8", errors="replace", cwd=str(work))
    return Out(work, proc)


# ── part 1: a fake claude binary, a fresh process per case ───────────────────────────────────────────────────────────
@unittest.skipUnless(POSIX, "the fake claude is a script with a shebang")
class TestAPickOnTheMacsCli(unittest.TestCase):
    """Claude Code 2.1.282: the diet's defaults."""

    @classmethod
    def setUpClass(cls):
        cls.job = _SCRATCH / "jobpick"
        shutil.rmtree(cls.job, ignore_errors=True)
        cls.job.mkdir(parents=True)
        cls.o = child(ROOT, "pick282", job=cls.job)

    def test_it_answered(self):
        self.assertTrue(self.o.result["ok"], self.o.result)
        self.assertEqual(self.o.result["result"], "[1, 2, 3]")
        self.assertEqual(self.o.result["paid"], [])
        self.assertEqual(len(self.o.calls), 1)

    def test_json_output_thinking_off_no_cache_a_cap_and_the_model_as_asked(self):
        self.assertEqual(self.o.after("--output-format"), "json")
        self.assertEqual(self.o.after("--model"), "claude-sonnet-5")
        self.assertEqual(self.o.policy_env(), {"MAX_THINKING_TOKENS": "0", "DISABLE_PROMPT_CACHING": "1",
                                               "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1350"})      # 1.5 x max_tokens 900
        self.assertNotIn("ANTHROPIC_API_KEY", self.o.calls[0]["env"])         # a plan call is never made on the API key
        self.assertEqual(self.o.calls[0]["stdin"], "pick the clips")

    def test_no_flag_the_cli_lacks(self):
        unknown = [f for f in self.o.flags() if f not in KNOWN_FLAGS_2_1_282]
        self.assertEqual(unknown, [])
        for f in NOT_ON_A_PLAIN_PICK:
            self.assertNotIn(f, self.o.flags(), f)
        self.assertNotIn("haiku", " ".join(self.o.calls[0]["argv"]).lower())

    def test_the_call_is_metered_by_its_kind(self):
        rec, = self.o.usage(self.job)
        self.assertEqual((rec["kind"], rec["billing"], rec["model"]), ("pick", "subscription", "claude-sonnet-5"))
        self.assertEqual(rec["policy"]["thinking"], "off")
        self.assertEqual(rec["in"], 5800)
        self.assertTrue(rec["ok"])


@unittest.skipUnless(POSIX, "the fake claude is a script with a shebang")
class TestWhatStaysAsItWas(unittest.TestCase):
    def test_script_outline_and_unnamed_calls_keep_their_settings(self):
        for kind in ("script", "outline", "grow", "autostyle", ""):
            with self.subTest(kind):
                o = child(ROOT, f"keep-{kind or 'unnamed'}", kind=kind)
                self.assertTrue(o.result["ok"], o.result)
                self.assertEqual(o.policy_env(), {}, kind)
                self.assertEqual(o.after("--model"), "claude-sonnet-5")
                self.assertEqual(o.after("--output-format"), "json")           # the meter only

    def test_an_old_cli_gets_no_haiku_and_a_new_one_does(self):
        old = child(ROOT, "focus282", kind="focus")
        self.assertEqual(old.after("--model"), "claude-sonnet-5")             # 2.1.282 has no Haiku 5.5: the caller's model
        new = child(ROOT, "focus296", kind="focus", version="2.1.296")
        self.assertEqual(new.after("--model"), "claude-haiku-5-5")
        chk = child(ROOT, "check296", kind="namesakes", version="2.1.296")
        self.assertEqual(chk.after("--model"), "claude-sonnet-5")             # a safety check stays on Sonnet until its A/B
        ab = child(ROOT, "checkab", kind="namesakes", version="2.1.296", env={"FRONTIER_TOKEN_AB_HAIKU_CHECKS": "1"})
        self.assertEqual(ab.after("--model"), "claude-haiku-5-5")

    def test_sonnet_55_keeps_thinking_because_it_cannot_be_turned_off(self):
        o = child(ROOT, "s55", model="claude-sonnet-5-5")
        self.assertNotIn("MAX_THINKING_TOKENS", o.policy_env())

    def test_every_ab_lever_is_off_in_a_default_run(self):
        o = child(ROOT, "noab")
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", o.policy_env())
        self.assertNotIn("--effort", o.flags())

    def test_a_default_run_is_not_a_pro_run(self):
        # no ~/.claude.json in the scratch HOME: the plan is unknown, so there is no saver and no budget ("never guessed")
        o = child(ROOT, "noplan")
        self.assertNotIn("Token saver ON", o.out)
        self.assertNotIn("Claude budget for this video", o.out)


@unittest.skipUnless(POSIX, "the fake claude is a script with a shebang")
class TestTheMasterSwitchRestoresToday(unittest.TestCase):
    TEXT = ["-p", "--model", "claude-sonnet-5", "--tools", "", "--strict-mcp-config", "--output-format", "text",
            "--no-session-persistence", "--disable-slash-commands", "--system-prompt"]

    @staticmethod
    def comparable(rec):
        env = {k: v for k, v in rec["env"].items() if not k.startswith(("FRONTIER_TOKEN_", "FAKE_CLAUDE", "DRIVER_"))}
        return {"argv": rec["argv"], "stdin": rec["stdin"], "env": env, "cwd": rec["cwd"]}

    def test_diet_0_text_call_is_the_old_call(self):
        o = child(ROOT, "off-text", env={"FRONTIER_TOKEN_DIET": "0"})
        self.assertTrue(o.result["ok"], o.result)
        self.assertEqual(o.calls[0]["argv"][:len(self.TEXT)], self.TEXT)
        self.assertEqual(len(o.calls[0]["argv"]), len(self.TEXT) + 1)         # + the system prompt text
        self.assertEqual(o.policy_env(), {})
        self.assertEqual(o.calls[0]["stdin"], "pick the clips")
        self.assertNotIn("claude_usage.jsonl", " ".join(p.name for p in o.work.rglob("*")))
        self.assertNotIn("claude_report.json", " ".join(p.name for p in o.work.rglob("*")))

    def test_diet_0_picture_call_is_the_read_tool_route(self):
        o = child(ROOT, "off-vision", call="vision", kind="footjudge.first", env={"FRONTIER_TOKEN_DIET": "0"})
        self.assertTrue(o.result["ok"], o.result)
        argv = o.calls[0]["argv"]
        self.assertEqual(argv[:12], ["-p", "--model", "sonnet", "--tools", "Read", "--allowedTools", "Read",
                                     "--permission-mode", "dontAsk", "--strict-mcp-config", "--output-format", "text"])
        self.assertNotIn("--input-format", argv)
        self.assertIn(str(_PIC), o.calls[0]["stdin"])
        self.assertTrue(o.calls[0]["stdin"].startswith("First read these image files so you can actually see them:"))
        self.assertEqual(o.policy_env(), {})

    def test_diet_0_is_the_base_trees_call_byte_for_byte(self):
        base = base_tree()
        if base is None:
            self.skipTest(f"no git checkout with {BASE_REF} here")
        cases = [("text", {"kind": "pick"}), ("text-script", {"kind": "script"}),
                 ("vision", {"call": "vision", "kind": "footjudge.first"})]
        for name, opts in cases:
            with self.subTest(name):
                a = child(base, "same-cwd", **opts)                              # (one folder: cwd / CC_CWD / HOME equal)
                a_calls = [self.comparable(r) for r in a.calls]
                b = child(ROOT, "same-cwd", env={"FRONTIER_TOKEN_DIET": "0"}, **opts)
                self.assertTrue(a.result["ok"] and b.result["ok"], (a.result, b.result))
                self.assertEqual(a_calls, [self.comparable(r) for r in b.calls])
                self.assertEqual(a.result["result"], b.result["result"])

    def test_the_diet_changes_only_what_it_says_to_a_text_call(self):
        base = base_tree()
        if base is None:
            self.skipTest(f"no git checkout with {BASE_REF} here")
        a = child(base, "same-cwd2")
        b = child(ROOT, "same-cwd2")
        ca, cb = self.comparable(a.calls[0]), self.comparable(b.calls[0])
        self.assertEqual(ca["stdin"], cb["stdin"])                               # the prompt itself is never touched
        self.assertEqual(ca["cwd"], cb["cwd"])
        self.assertEqual([x for x in cb["argv"] if x not in ("json",)], [x for x in ca["argv"] if x not in ("text",)])
        extra = {k: v for k, v in cb["env"].items() if ca["env"].get(k) != v}
        self.assertEqual(extra, {"MAX_THINKING_TOKENS": "0", "DISABLE_PROMPT_CACHING": "1",
                                 "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1350"})
        self.assertEqual({k for k in ca["env"] if k not in cb["env"]}, set())


@unittest.skipUnless(POSIX, "the fake claude is a script with a shebang")
class TestAPlanLimit(unittest.TestCase):
    SESSION = "limit:You've hit your session limit · resets 3:45pm"
    WEEKLY = "limit:You've hit your weekly limit · resets Mon 12:00am"

    def session(self, label, env=None, **kw):
        job = _SCRATCH / f"job-{label}"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        t0 = _utc(2026, 10, 12, 14)
        o = child(ROOT, label, mode=self.SESSION, clock=t0, reset=t0 + 6300, job=job, env=env, **kw)
        return o, job

    def test_the_call_waits_for_the_reset_and_goes_on(self):
        o, job = self.session("limit-wait")
        r = o.result
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["result"], "[1, 2, 3]")
        self.assertEqual(r["paid"], [], "the paid API must not be touched while a plan limit is waited out")
        self.assertGreaterEqual(sum(r["sleeps"]), 6300 - 1)                        # 14:00 -> 15:45 on the simulated clock
        self.assertLess(sum(r["sleeps"]), 6300 + 700)                              # and not hours more
        self.assertGreaterEqual(len(o.calls), 3)                                   # asked, tried again, went through
        self.assertTrue(any(r["limit_file_seen"]), "claude_limit.json is there while it waits")
        self.assertFalse((job / "claude_limit.json").exists(), "and gone when the wait is over")
        self.assertIn("⏸ Claude", o.out)
        self.assertIn("▶ Claude: your plan's session limit is over", o.out)
        # the CLI was never asked to leave the plan: the API key stays out of its environment on every try
        self.assertTrue(all("ANTHROPIC_API_KEY" not in c["env"] for c in o.calls))

    def test_a_reset_days_away_is_not_waited_for_and_not_paid_for(self):
        job = _SCRATCH / "job-weekly"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        t0 = _utc(2026, 10, 15, 14)                                                # a Thursday; "Mon 12:00am" is 3.4 days on
        o = child(ROOT, "limit-weekly", mode=self.WEEKLY, clock=t0, job=job)
        self.assertFalse(o.result["ok"])
        self.assertEqual(o.result["paid"], [])
        self.assertEqual(sum(o.result.get("sleeps") or []), 0)
        self.assertEqual(len(o.calls), 1)
        self.assertIn("pay_on_limit", o.result["exit"])
        lim = json.loads((job / "claude_limit.json").read_text(encoding="utf-8"))
        self.assertTrue(lim["gave_up"])

    def test_pay_on_limit_is_the_opt_in_for_the_paid_api(self):
        o, _job = self.session("limit-pay", env={"CLAUDE_FALLBACK": "pay_on_limit"})
        self.assertTrue(o.result["paid"], "CLAUDE_FALLBACK=pay_on_limit hands a limit to the API")
        self.assertLess(sum(o.result["sleeps"]), 600)                         # no 1 h 45 min wait: only a retry's pause

    def test_the_master_switch_is_the_old_behaviour_the_paid_api_takes_over(self):
        o, _job = self.session("limit-off", env={"FRONTIER_TOKEN_DIET": "0"})
        self.assertTrue(o.result["paid"], "before the diet a plan limit fell to the API when a key was set")
        self.assertLess(sum(o.result["sleeps"]), 600)                         # no wait for the reset

    def test_a_chat_a_person_waits_on_fails_at_once(self):
        job = _SCRATCH / "job-chat"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        t0 = _utc(2026, 10, 12, 14)
        o = child(ROOT, "limit-chat", kind="timeline.chat", mode=self.SESSION, clock=t0, reset=t0 + 6300, job=job)
        self.assertFalse(o.result["ok"])
        self.assertEqual(sum(o.result.get("sleeps") or []), 0)
        self.assertEqual(o.result["paid"], [])
        self.assertIn("session limit", o.result["exit"])


@unittest.skipUnless(POSIX, "the fake claude is a script with a shebang")
class TestFolioReadsTheVerboseArray(unittest.TestCase):
    """folio._call ran json.loads(stdout).get(...): with the user's own `verbose` setting the CLI prints an array."""

    def call(self, array):
        work = _SCRATCH / ("folio-array" if array else "folio-object")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "log.jsonl").write_text("", encoding="utf-8")
        env = dict(os.environ, FAKE_CLAUDE_LOG=str(work / "log.jsonl"), FAKE_CLAUDE_MODE=str(work / "mode.txt"),
                   FAKE_CLAUDE_ANSWER="a drawing")
        if array:
            env["FAKE_CLAUDE_ARRAY"] = "1"
        engine = types.SimpleNamespace(CLAUDE_PROVIDER="claudecode", _claude_exe=lambda: str(_BIN / "claude"),
                                       _cc_env=lambda: env, CC_CWD=work, CC_TIMEOUT=60)
        sys.path.insert(0, str(ROOT))
        import folio
        with mock.patch.object(folio.time, "sleep", lambda s: None):
            return folio._call(engine, "static system", "the user part", "test")

    def test_array_and_object_give_the_same_text(self):
        self.assertEqual(self.call(False), "a drawing")
        self.assertEqual(self.call(True), "a drawing")


# ── part 2: the hooks the integrator wired ───────────────────────────────────────────────────────────────────────────
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
os.environ.setdefault("CC_CWD", str(_SCRATCH / "cc_cwd"))
sys.path.insert(0, str(ROOT))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import make_video as mv  # noqa: E402


class Engine:
    """The slice of make_video the hooks read: token_saver / budget_left / token_skipped, and a log."""

    def __init__(self, saver_on=False, knobs=None, no=()):
        self.saver = {"on": saver_on, "mode": "on" if saver_on else "off", "tier": "pro", "why": "test",
                      "knobs": dict(knobs if knobs is not None else (mv.SAVER_KNOBS if saver_on else {}))}
        self.no, self.asked, self.skipped, self.logs = set(no), [], [], []

    def token_saver(self, probe=False):
        return self.saver

    def budget_left(self, kind, est_usd=0.0):
        self.asked.append(kind)
        return kind not in self.no

    def token_skipped(self, kind, what="", why=""):
        self.skipped.append((kind, what, why))

    def log(self, m):
        self.logs.append(str(m))


class _Env(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_TOKEN_", "FRONTIER_CLAUDE_", "FOOTJUDGE_")) or k in ("GEMINI_API_KEY", "OPENLUX_API_KEY"):
                os.environ.pop(k)
        self.tmp = Path(tempfile.mkdtemp(prefix="case_", dir=str(_SCRATCH)))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestTheSaverPublishesOnlyWhatIsWired(_Env):
    def test_the_knobs(self):
        self.assertEqual(set(mv.SAVER_KNOBS), {"cli_slots", "topup", "photofx_views", "director_chunk_s"})
        self.assertEqual((mv.SAVER_KNOBS["topup"], mv.SAVER_KNOBS["photofx_views"], mv.SAVER_KNOBS["director_chunk_s"],
                          mv.SAVER_KNOBS["cli_slots"]), (0, 4, 210, 3))
        os.environ["FRONTIER_TOKEN_SAVER"] = "on"
        self.assertEqual(set(mv.token_saver()["knobs"]), set(mv.SAVER_KNOBS))
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertEqual(mv.token_saver()["knobs"], {})

    def test_every_knob_is_read_by_some_module(self):
        src = {n: (ROOT / n).read_text(encoding="utf-8") for n in ("make_video.py", "photofx.py", "director.py")}
        for knob, where in (("cli_slots", "make_video.py"), ("photofx_views", "photofx.py"),
                            ("director_chunk_s", "director.py")):
            self.assertIn(f'"{knob}"', src[where], knob)
        self.assertIn('SAVER_KNOBS.get("topup")', src["make_video.py"])            # budget_left("topup"), asked by youtube.topup
        self.assertIn('_budget_ok(engine, "topup")', (ROOT / "youtube.py").read_text(encoding="utf-8"))

    def test_the_start_of_render_line_says_only_what_is_done(self):
        src = (ROOT / "make_video.py").read_text(encoding="utf-8")
        i = src.index("Token saver ON (")
        line = src[i:src.index("turns it off)", i)]
        for word in ("top-up", "photo views", "director stretches", "calls at once"):
            self.assertIn(word, line)
        for word in ("fact-check", "Opus", "Sonnet 5.5", "wide footage pick"):
            self.assertNotIn(word, line, f"the line must not promise {word}")

    def test_factcheck_translate_keeps_its_thinking(self):
        self.assertEqual(mv.call_policy("factcheck.translate")["thinking"], "keep")
        self.assertEqual(mv.call_policy("factcheck.verdict")["thinking"], "off")


class TestFootageHooks(_Env):
    def test_budget_ok(self):
        import youtube as yt
        self.assertTrue(yt._budget_ok(None, "topup"))
        self.assertTrue(yt._budget_ok(types.SimpleNamespace(), "topup"))
        self.assertFalse(yt._budget_ok(Engine(no=("topup",)), "topup"))
        self.assertTrue(yt._budget_ok(Engine(no=("topup",)), "wide"))
        boom = types.SimpleNamespace(budget_left=lambda k: 1 / 0)
        self.assertTrue(yt._budget_ok(boom, "topup"))                         # a budget never stops a video

    def _topup(self, engine, refused=""):
        import speedlog
        import youtube as yt
        job = self.tmp / "job"
        (job / "youtube").mkdir(parents=True, exist_ok=True)
        speedlog.set_job(job)
        needs = [{"w": w, "t": 6.0 * w, "dur": 6.0, "beat": True, "mode": "literal", "text": f"sentence {w}",
                  "subject": "Dubai harbour 1979", "need": "the harbour", "q": "Dubai harbour 1979", "q2": "",
                  "qs": ["Dubai harbour 1979"], "person": ""} for w in range(3)]
        rows = [{"path": str(job / "youtube" / "yt_000_0.mp4"), "w": 0, "t": 0, "order": 0, "dur": 2.5,
                 "video": "vid00000000", "start": 0.0, "end": 4.5}]
        info = {"vid00000000": {"id": "vid00000000", "title": "Dubai harbour", "channel": "AP", "height": 1080,
                                "usable": [{"i": i, "start": 6.0 * i, "end": 6.0 * i + 4.5, "shows": f"harbour {i}",
                                            "kind": "news", "text": "none", "logo": ""} for i in range(20)]}}
        picked = []

        def pick(b, v, cat=None):
            picked.append([x["w"] for x in b])
            return []
        with mock.patch.object(yt, "want_seconds", return_value=60.0), \
                mock.patch.object(yt, "access_hint", return_value=refused):
            yt.topup(engine, job, list(rows), needs, info, [], {}, pick, lambda jobs: None, {}, True)
        speedlog.set_job(None)
        return picked

    def test_the_topup_asks_the_budget_first_and_stops_when_it_is_no(self):
        e = Engine(no=("topup",))
        self.assertEqual(self._topup(e), [])
        self.assertEqual(e.asked, ["topup"])
        self.assertTrue(any("top-up left out" in m for m in e.logs))
        e2 = Engine()
        self.assertTrue(self._topup(e2))                                         # the budget says yes: asked, as before
        self.assertEqual(e2.asked[0], "topup")

    def test_with_the_real_engine_the_saver_leaves_the_topup_out_and_writes_it_down(self):
        import youtube as yt
        os.environ["FRONTIER_TOKEN_SAVER"] = "on"
        with mock.patch.object(mv, "log", lambda *a, **k: None):
            mv._budget_start(self.tmp / "job")
            try:
                self.assertEqual(self._topup(mv), [])
                sk = mv._budget_summary()["skipped"]
            finally:
                mv._budget_end()
        self.assertEqual(sk["topup"]["n"], 1)
        self.assertTrue(sk["topup"]["saver"])
        os.environ["FRONTIER_TOKEN_SAVER"] = "off"
        with mock.patch.object(mv, "log", lambda *a, **k: None):
            self.assertTrue(self._topup(mv))                                     # off: as before

    def test_the_wide_pass_asks_the_budget_before_its_picks(self):
        import inspect
        import youtube as yt
        src = inspect.getsource(yt.fetch_clips)
        i, j = src.index('_budget_ok(engine, "wide")'), src.index('picks_pass(engine, [(b, wide_videos(b))')
        self.assertLess(i, j)

    def test_second_eyes(self):
        import footjudge as fj
        spent = Engine(no=("footjudge.second",))
        self.assertEqual(fj._second_eyes(None, "claude"), ("claude", True))
        self.assertEqual(fj._second_eyes(Engine(), "claude"), ("claude", True))
        self.assertEqual(fj._second_eyes(spent, "gemini"), ("gemini", True))      # not Claude: no question asked
        self.assertEqual(spent.asked, [])
        self.assertEqual(fj._second_eyes(spent, "claude"), ("claude", False))     # spent, no key: the first look stands
        self.assertTrue(any("left out" in m for m in spent.logs))
        os.environ["OPENLUX_API_KEY"] = "k"
        self.assertEqual(fj._second_eyes(spent, "claude")[0], "openlux")
        os.environ["GEMINI_API_KEY"] = "k"
        self.assertEqual(fj._second_eyes(spent, "claude"), ("gemini", True))      # Gemini first: no Claude tokens
        fj._DEAD.add("gemini")
        try:
            self.assertEqual(fj._second_eyes(spent, "claude")[0], "openlux")
        finally:
            fj._DEAD.discard("gemini")

    def test_the_second_look_is_not_asked_once_the_budget_is_spent(self):
        import footjudge as fj

        class E(Engine):
            def __init__(self, **kw):
                super().__init__(**kw)
                self.vision = []

            def claude_vision(self, prompt, paths, model="", max_tokens=2000):
                self.vision.append(prompt[:24])
                labs = re.findall(r"^(C\d+) \u2014 ", prompt, re.M)
                return json.dumps([{"id": lab, "verdict": "replace", "match": "literal", "problem": "logo", "where": "",
                                    "reason": "a logo"} for lab in labs])
        items = []
        for k in range(2):
            p = self.tmp / f"yt_{k:03d}_0.mp4"
            p.write_bytes(b"clip%d" % k)
            items.append({"id": p.name, "path": str(p), "dur": 4.0, "_frames": ["f"], "words": f"w {k}", "line": "x",
                          "src": "src", "note": "n", "subject": "s", "mode": "literal", "context": "",
                          "row": {"video": f"v{k}", "start": 1.0, "end": 5.0}})

        def run(engine, name):
            with mock.patch.object(fj, "sheet", side_effect=lambda rows, dest, captions=False: dest), \
                    mock.patch.object(fj, "_vc_read", lambda *a, **k: {}), \
                    mock.patch.object(fj, "_vc_write", lambda *a, **k: None):
                return fj.judge(engine, [dict(it) for it in items], "t", self.tmp / name, tag="sheet")
        yes, no = E(), E(no=("footjudge.second",))
        run(yes, "fj1")
        res = run(no, "fj2")
        self.assertEqual(len(yes.vision), 2)                   # the first look, then the second look
        self.assertEqual(len(no.vision), 1)                    # budget spent, no Gemini key: the first look only
        self.assertEqual(yes.asked, ["footjudge.second"])
        self.assertEqual(no.asked, ["footjudge.second"])
        self.assertTrue(all(r["verdict"] == "replace" for r in res.values()))      # and its verdict stands


class TestPhotoViews(_Env):
    def cands(self, n=10):
        from PIL import Image
        import numpy as np
        got = []
        for i in range(n):
            rng = np.random.RandomState(100 + i)
            im = Image.fromarray((rng.rand(48, 64, 3) * 255).astype("uint8"))
            p = self.tmp / f"c{i:02d}.jpg"
            im.save(p, "JPEG", quality=92)
            got.append(({"url": f"https://x/{i}", "source": f"s{i}", "title": f"photo {i}", "size": [64, 48]}, p))
        return got

    def test_saver_views(self):
        import photofx
        on, off = Engine(saver_on=True), Engine()
        self.assertEqual(photofx._saver_views(on, 10), 4)
        self.assertEqual(photofx._saver_views(on, 4), 0)                          # nothing to cut
        self.assertEqual(photofx._saver_views(off, 10), 0)
        self.assertEqual(off.asked, ["photofx.views"])                            # the budget was asked, said yes
        self.assertEqual(photofx._saver_views(Engine(no=("photofx.views",)), 10), 4)
        self.assertEqual(photofx._saver_views(Engine(no=("photofx.views",)), 3), 0)
        self.assertEqual(photofx._saver_views(None, 10), 0)
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertEqual(photofx._saver_views(on, 10), 0)

    def test_four_views_with_the_saver_ten_without(self):
        import photofx
        got, trace, said = self.cands(), {}, []
        e = Engine(saver_on=True)
        out = photofx._ab_fewer(got, trace, said.append, "Kim", mv=e)
        self.assertEqual(len(out), 4)
        self.assertEqual([c["url"] for c, _ in out], [c["url"] for c, _ in got[:4]])
        self.assertTrue(trace.get("degraded"))                                    # "none works" proves nothing now
        self.assertEqual(e.skipped[0][0], "photofx.views")
        self.assertIn("4 views instead of 10", e.skipped[0][1])
        self.assertIn("token saver", said[0])
        self.assertIs(photofx._ab_fewer(got, {}, lambda m: None, "Kim", mv=Engine()), got)         # off: untouched
        self.assertIs(photofx._ab_fewer(got, {}, lambda m: None, "Kim"), got)                      # no engine: untouched

    def test_a_match_cut_only_loses_copies(self):
        import photofx
        out = photofx._ab_fewer(self.cands(), {}, lambda m: None, "x", cap=False, mv=Engine(saver_on=True))
        self.assertEqual(len(out), 10)

    def test_the_stricter_of_the_ab_lever_and_the_saver_wins(self):
        import photofx
        os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = "6"
        self.assertEqual(len(photofx._ab_fewer(self.cands(), {}, lambda m: None, "x", mv=Engine(saver_on=True))), 4)
        self.assertEqual(len(photofx._ab_fewer(self.cands(), {}, lambda m: None, "x", mv=Engine())), 6)

    def test_the_spotlight_shows_claude_four_photos_on_a_pro_plan(self):
        import photofx
        seen = []

        def vision(prompt, paths, model=None, max_tokens=2000):
            seen.append(len(paths))
            return '{"picks": []}'
        got = self.cands()
        os.environ["FRONTIER_TOKEN_SAVER"] = "on"
        with mock.patch.object(mv, "claude_vision", vision), mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(photofx, "people_reuse_spot", lambda *a, **k: None), \
                mock.patch.object(photofx, "neg_get", lambda *a, **k: None), \
                mock.patch.object(photofx, "neg_put", lambda *a, **k: None), \
                mock.patch.object(photofx, "_people_candidates", lambda *a, **k: list(got)):
            for saver, n in (("on", 4), ("off", 10)):
                os.environ["FRONTIER_TOKEN_SAVER"] = saver
                with self.assertRaises(ValueError):
                    photofx.source_spotlight(mv, {"subject": "Kim", "query": f"Kim {saver}"}, self.tmp / f"spot-{saver}")
                self.assertEqual(seen[-1], n, saver)


class TestDirectorStretches(_Env):
    def test_chunk_s(self):
        import director as D
        self.assertEqual(D._chunk_s(None), D.CHUNK_S)
        self.assertEqual(D._chunk_s(Engine()), D.CHUNK_S)
        self.assertEqual(D._chunk_s(Engine(saver_on=True)), 210.0)
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertEqual(D._chunk_s(Engine(saver_on=True)), D.CHUNK_S)

    def test_a_longer_chunk_of_its_own_is_kept(self):
        import director as D
        with mock.patch.object(D, "CHUNK_S", 300.0):
            self.assertEqual(D._chunk_s(Engine(saver_on=True)), 300.0)

    def test_chunks(self):
        import director as D
        self.assertEqual(D._chunks([], 600, 60), [(0.0, 60.0, True), (60.0, 210.0, False), (210.0, 360.0, False),
                                                 (360.0, 510.0, False), (510.0, 600.0, False)])
        self.assertEqual(D._chunks([], 600, 60, 210.0), [(0.0, 60.0, True), (60.0, 270.0, False), (270.0, 480.0, False),
                                                        (480.0, 600.0, False)])

    def test_plan_cuts_its_share_caps_with_the_same_stretches(self):
        import inspect
        import director as D
        self.assertIn("chunk_s * math.floor", inspect.getsource(D.plan))
        self.assertIn("_chunks(rows, total, hook, chunk_s)", inspect.getsource(D._draft))


class TestEveryDefault(_Env):
    """The whole switch matrix, read by calling each module's own helper in a clean environment (MERGE.md T4)."""

    LOSSLESS_MV = "METER POLICY THINKING CACHE_TTL MAX_OUT HAIKU CLI_ARGS SYSTEM JSON JSON_SCHEMA INLINE_VISION LIMIT_WAIT".split()

    def test_the_lossless_levers_are_on(self):
        import director as D
        import factcheck as FC
        import llm_cache
        import youtube as yt
        for n in self.LOSSLESS_MV:
            self.assertTrue(mv._token_on(n), n)
        for n in "FOOTAGE_SYSTEM FOOTAGE_CATALOG TOPUP_SKIP BEATS_MISSING VERDICT_CACHE".split():
            self.assertTrue(yt._tok(n), n)
        for n in "DIRECTOR_SYSTEM DIRECTOR_REDRAFT".split():
            self.assertTrue(D._lever(n), n)
        self.assertTrue(FC._lever("FACTCHECK_CACHE"))
        self.assertTrue(llm_cache.enabled())

    def test_the_saver_and_the_budget_need_a_plan_that_was_read(self):
        os.environ["HOME"] = str(self.tmp)                    # no ~/.claude.json: the plan is not known, nothing is guessed
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        with mock.patch.object(mv, "_TIER", {}), mock.patch.object(mv.Path, "home", classmethod(lambda cls: self.tmp)):
            self.assertFalse(mv.token_saver()["on"])
            self.assertIsNone(mv.budget_usd())

    def test_every_ab_lever_is_off_and_the_master_wins(self):
        import cinema
        import factcheck as FC
        import footjudge as fj
        import headlines
        import photofx
        import soundbites
        import threed
        import youtube as yt
        eng = types.SimpleNamespace(CLAUDE_PROVIDER="anthropic", log=lambda m: None)
        probes = {"EFFORT": lambda: mv._token_ab("EFFORT"), "HAIKU_CHECKS": lambda: mv._token_ab("HAIKU_CHECKS"),
                  "LABEL_BATCH": lambda: mv._token_ab("LABEL_BATCH"), "VISION_SONNET5": lambda: mv._token_ab("VISION_SONNET5"),
                  "COMPACT_SHOTS": lambda: yt._ab("COMPACT_SHOTS"), "WIDE_VIDEOS": lambda: yt._ab("WIDE_VIDEOS"),
                  "WIDE_SHOTS": lambda: yt._ab("WIDE_SHOTS"), "BEAT_QUERIES": lambda: yt._ab("BEAT_QUERIES"),
                  "HAIKU_NAMESAKES": lambda: yt._ab("HAIKU_NAMESAKES"), "SHEET_RESIZE": lambda: fj._ab("SHEET_RESIZE"),
                  "STRICT_GEMINI": lambda: fj._ab("STRICT_GEMINI"), "PHOTOFX_VIEWS": photofx._ab_views,
                  "PHOTOFX_FACES": lambda: photofx._token_ab("PHOTOFX_FACES"),
                  "FACTCHECK_BUDGET": lambda: FC._token_ab("FACTCHECK_BUDGET"),
                  "FACTCHECK_TWO_STAGE": lambda: FC._two_stage_model(eng),
                  "FACTCHECK_INHERIT": lambda: FC._token_ab("FACTCHECK_INHERIT"),
                  "THREED_SONNET": threed._ab_target,
                  "HAIKU_HEADLINES_CHECK": lambda: headlines._ab_haiku(eng, "headlines.check", vision=True),
                  "HAIKU_SOUNDBITES_CLEAN": lambda: soundbites._ab_haiku(eng, "soundbites.clean", vision=True),
                  "HAIKU_SAME_PERSON": lambda: cinema._ab_haiku(eng, "same_person")}
        self.assertEqual(len(probes), 20)                     # the 20 rows of README-TOKENS.md's Lab table
        tok = (ROOT / "README-TOKENS.md").read_text(encoding="utf-8")
        for name, probe in probes.items():
            with self.subTest(name):
                self.assertFalse(probe(), f"{name} must be off by default")
                self.assertIn(f"FRONTIER_TOKEN_AB_{name}", tok, "and the Lab table lists it")
                os.environ[f"FRONTIER_TOKEN_AB_{name}"] = "1"
                self.assertTrue(probe(), f"{name}=1 turns it on")
                os.environ["FRONTIER_TOKEN_DIET"] = "0"
                self.assertFalse(probe(), f"FRONTIER_TOKEN_DIET=0 turns {name} off")
                os.environ.pop("FRONTIER_TOKEN_DIET")
                os.environ.pop(f"FRONTIER_TOKEN_AB_{name}")


class TestTheRestOfTheRequests(_Env):
    def test_timeline_calls_a_person_waits_on_do_not_wait_for_a_limit(self):
        try:
            import timeline
        except ImportError as e:                                                  # noqa: BLE001
            self.skipTest(f"timeline needs {e}")
        self.assertIsInstance(timeline._no_limit_wait(types.SimpleNamespace()), contextlib.nullcontext)
        with timeline._no_limit_wait(mv):
            self.assertFalse(getattr(mv._LIMIT_TLS, "wait", True))
        self.assertTrue(getattr(mv._LIMIT_TLS, "wait", True))
        src = (ROOT / "timeline.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"_claude_kind\(mv, \"timeline\.(pick|chat)\"[^\n]*\), _no_limit_wait\(mv\)", src)), 2)

    def test_a_pods_claude_files_come_home(self):
        from farm import runner
        names = dict(runner.KEEP_AS)
        for src in ("claude_usage.jsonl", "claude_report.json", "claude_limit.json", "_timings.jsonl", "_events.jsonl"):
            self.assertIn(src, names)
        self.assertEqual(names["claude_usage.jsonl"], "pod_claude_usage.jsonl")
        self.assertEqual(names["claude_report.json"], "pod_claude_report.json")

    def test_the_studio_words_a_spend_limit_and_an_unreadable_reset(self):
        import studio_api as sa
        now = 1_900_000_000.0
        base = {"family": "all", "since": now - 5, "next": now + 600, "deadline": now + 18000, "gave_up": True,
                "stop": True, "msg": "x"}
        spend = sa._limit_view(dict(base, what="spend", msg="You've hit your org's monthly spend limit"), now)
        self.assertTrue(spend["gave_up"] and spend["stop"])
        self.assertIn("raise it on claude.ai", spend["text"])
        self.assertNotIn("stopped waiting", spend["text"])
        self.assertIn("pay_on_limit", spend["sub"])
        self.assertIn("monthly spend limit", spend["msg"])
        shared = sa._limit_view(dict(base, what="budget"), now)
        self.assertIn("shared budget", shared["text"])
        unread = sa._limit_view(dict(base, what="weekly"), now)
        self.assertIn("cannot tell when it resets", unread["text"])
        late = sa._limit_view(dict(base, what="weekly", stop=False, until=now + 90000), now)
        self.assertIn("stopped waiting", late["text"])                              # a reset it could read but will not wait for
        waiting = sa._limit_view(dict(base, what="session", gave_up=False, stop=False, until=now + 3600), now)
        self.assertTrue(waiting["waiting"])
        self.assertEqual(sa._SKIP_WHAT["director.chunks"], "the director's shorter stretches")

    def test_the_readme_links_the_token_page_and_the_saver_text_is_honest(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("(README-TOKENS.md)", readme)
        tok = (ROOT / "README-TOKENS.md").read_text(encoding="utf-8")
        i = tok.index("**Token saver**")
        para = tok[i:i + 1800]
        self.assertIn("director stretches of 210", para)
        self.assertIn("never touches", para)
        self.assertNotIn("flagged sentences only", para)
        self.assertNotIn("Sonnet 5.5 for engines that would otherwise use Opus", para)


if __name__ == "__main__":
    unittest.main()
