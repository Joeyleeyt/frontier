#!/usr/bin/env python3
"""ask.py — the voice and the downloads (this workspace holds no keys: a program outside does it and hands the file back).

  python site/ask.py voice <script.txt> <out.mp3> [<script2.txt> <out2.mp3> …]     one take each, several at once
  python site/ask.py video <url> <out.mp4> [--from S --to S] [--height 1080]
  python site/ask.py videos <list.txt>        one per line:  name url [from to]   -> research/<film>/src/name.mp4 with --dir
                                              [--dir research/<film>/src]          four at a time
  python site/ask.py subs <url> <out.txt>     the video's own captions: "seconds text"
  python site/ask.py info <url> [<url> …]     title, channel, date, length, views, description
  python site/ask.py search "<query>" [--n 12]
"""
import argparse, json, os, re, shutil, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REQ, DROP = Path(os.environ["MYSTERY_REQ"]), Path(os.environ["MYSTERY_DROP"])


def ask(d, out=None, wait=2400):
    n = "%s_%d_%d" % (d["kind"], time.time_ns() // 1000, os.getpid())
    REQ.mkdir(parents=True, exist_ok=True)
    t = REQ / (n + ".tmp"); t.write_text(json.dumps(d), encoding="utf-8"); t.replace(REQ / (n + ".json"))
    a, end = DROP / (n + ".json"), time.time() + wait
    while not a.exists():
        if time.time() > end:
            return {"ok": False, "error": "no answer after %d minutes" % (wait // 60)}
        time.sleep(0.7)
    r = json.loads(a.read_text(encoding="utf-8"))
    if r.get("ok") and out and r.get("file"):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DROP / r["file"], out)
    return r


def text_of(f):
    """a chapter's script without its [CLIP …] paragraphs: those are heard from the clip"""
    ps = re.split(r"\n\s*\n", Path(f).read_text(encoding="utf-8"))
    return "\n\n".join(p for p in ps if not p.strip().startswith("["))


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("kind", choices=["voice", "video", "videos", "subs", "info", "search"]); ap.add_argument("args", nargs="+")
ap.add_argument("--from", dest="a", type=float); ap.add_argument("--to", dest="b", type=float)
ap.add_argument("--height", type=int, default=1080); ap.add_argument("--n", type=int, default=12); ap.add_argument("--dir", default=".")
A = ap.parse_args()
bad = 0


def show(name, r):
    global bad
    bad += not r.get("ok")
    print(name, "ok" if r.get("ok") else "FAILED", json.dumps({k: v for k, v in r.items() if k not in ("ok", "file", "info", "videos")}, ensure_ascii=False), flush=True)


if A.kind == "voice":
    L = list(zip(A.args[::2], A.args[1::2]))
    with ThreadPoolExecutor(3) as ex:
        for (s, o), r in zip(L, ex.map(lambda x: ask({"kind": "voice", "text": text_of(x[0])}, x[1]), L)):
            show(o, r)
elif A.kind == "video":
    show(A.args[1], ask({"kind": "video", "url": A.args[0], "from": A.a, "to": A.b, "height": A.height}, A.args[1]))
elif A.kind == "videos":
    L = [x.split() for x in open(A.args[0], encoding="utf-8") if x.strip() and not x.startswith("#")]

    def one(x):
        o = Path(A.dir) / (re.sub(r"[^\w-]", "", x[0]) + ".mp4")
        if o.exists():
            return x[0], {"ok": True, "note": "already here"}
        f = (float(x[2]), float(x[3])) if len(x) > 3 else (None, None)
        return x[0], ask({"kind": "video", "url": x[1], "from": f[0], "to": f[1], "height": A.height}, o)
    with ThreadPoolExecutor(4) as ex:
        for n, r in ex.map(one, L):
            show(n, r)
elif A.kind == "subs":
    show(A.args[1], ask({"kind": "subs", "url": A.args[0]}, A.args[1]))
elif A.kind == "info":
    with ThreadPoolExecutor(4) as ex:
        for u, r in zip(A.args, ex.map(lambda u: ask({"kind": "info", "url": u}), A.args)):
            show(u, r); print(json.dumps(r.get("info") or {}, ensure_ascii=False, indent=1))
else:
    r = ask({"kind": "search", "q": " ".join(A.args), "n": A.n})
    show("search", r)
    for v in r.get("videos") or []:
        print("%s  %5ss  %9s views  %s — %s" % (v["id"], int(v.get("duration") or 0), v.get("view_count") or "?", v.get("channel"), v.get("title")))
sys.exit(1 if bad else 0)
