#!/usr/bin/env python3
"""tests/test_workflow_custom.py — Workflows → "Custom step (Claude Code)" (workflow_custom.py), offline.

    python3 tests/test_workflow_custom.py

A stand-in `claude` on PATH answers like `claude -p --output-format json`: the RESULT line is merged into what goes on,
{"stop": …} ends the run, a failed CLI and a step past its time limit fail the step, Stop stops it. Nothing is spent.
"""

import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-custom-test-"))
os.environ["FRONTIER_WORKFLOWS_DIR"] = str(TMP / "workflows")
BIN = TMP / "bin"
BIN.mkdir()
os.environ["PATH"] = f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}"

import workflow_custom as C                                       # noqa: E402
from workflows import StepError                                  # noqa: E402

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


def fake(answer: str = "", code: int = 0, sleep: float = 0, is_error: bool = False):
    f = BIN / "claude"
    body = json.dumps({"type": "result", "result": answer, "is_error": is_error, "total_cost_usd": 0.0})
    f.write_text("#!/bin/sh\n"
                 f"echo \"$@\" > {TMP}/args.txt\n"
                 f"sleep {sleep}\n"
                 f"cat <<'JSON'\n{body}\nJSON\n"
                 f"exit {code}\n", encoding="utf-8")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)


class Ctx:
    def __init__(self):
        self.run = {"id": "20261012-230000-abc123", "steps": [{"node": "n9", "type": C.BLOCK, "state": "running"}]}
        self.stop, self.lines = threading.Event(), []

    def say(self, line):
        self.lines.append(line)


check(C.parse('Done.\nRESULT {"title": "B"}') == {"title": "B"}, "parse: the last RESULT line")
check(C.parse("**RESULT** {}") == {} and C.parse("no result") == {} and C.parse("RESULT [1]") == {},
      "parse: empty, missing, not an object")
check(C.first_line("## Posted it\nRESULT {}") == "Posted it", "first line without markdown")

INP = {"title": "Jak vypadá den Kim Čong-una", "slug": "kim-day", "note": "from the block before"}
fake('I made the title punchier.\nRESULT {"title": "Kimův den: 24 hodin strachu"}')
out = C._run({"prompt": "Make the title punchier", "name": "Punchier", "access": "answer", "minutes": 1}, INP, Ctx())
check(out["title"] == "Kimův den: 24 hodin strachu" and out["slug"] == "kim-day", "result merged, the rest passes on")
check(out["note"].startswith("Punchier: I made the title punchier"), "note: the step name + the first line")
args = (TMP / "args.txt").read_text()
check("--tools" in args and "--output-format json" in args, "answer-only runs with no tools, JSON out")
check("Make the title punchier" in args and "kim-day" in args and "from the block before" not in args,
      "the prompt carries the task and the input (without the old note)")
check(any(p.name.endswith("-n9.txt") for p in (TMP / "workflows" / "custom").iterdir()), "the whole answer is kept")

fake("It is about sport.\nRESULT {\"stop\": \"sport is off-topic\"}")
try:
    C._run({"prompt": "stop on sport"}, INP, Ctx())
    raise AssertionError("no stop")
except StepError as e:
    check("sport is off-topic" in str(e), "RESULT stop ends the run with the reason")

fake("", code=1, is_error=True)
try:
    C._run({"prompt": "x"}, INP, Ctx())
    raise AssertionError("no error")
except StepError as e:
    check("did not finish" in str(e), "a failed CLI fails the step")

try:
    C._run({"prompt": ""}, INP, Ctx())
    raise AssertionError("no error")
except StepError as e:
    check("Write what this step should do" in str(e), "an empty prompt asks for one")

fake("slow", sleep=30)
ctx = Ctx()
threading.Timer(1.5, ctx.stop.set).start()
t0 = time.time()
try:
    C._run({"prompt": "x", "minutes": 5}, INP, ctx)
    raise AssertionError("not stopped")
except StepError as e:
    check(str(e) == "stopped" and time.time() - t0 < 10, "Stop kills the CLI at once")

out_meta = C.TOOLS["work"]
check("acceptEdits" in out_meta and "Bash Read Write Edit Glob Grep WebFetch WebSearch" in out_meta,
      "work: edits and commands allowed without asking")

shutil.rmtree(TMP, ignore_errors=True)
print(f"workflow_custom: {len(OK)} checks passed")
