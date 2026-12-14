"""CLI: python -m intros presets | pick TITLE [--script F] [--minutes N] | contract PID | plan JOB [--preset P] | qc JOB"""
import argparse
import json
import sys
from pathlib import Path

from . import presets as PR, picker, plan as PL


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m intros")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("presets")
    a = sub.add_parser("pick")
    a.add_argument("title")
    a.add_argument("--script")
    a.add_argument("--minutes", type=float, default=0.0)
    a.add_argument("--channel")
    c = sub.add_parser("contract")
    c.add_argument("pid")
    p = sub.add_parser("plan")
    p.add_argument("job")
    p.add_argument("--preset")
    p.add_argument("--title", default="")
    q = sub.add_parser("qc")
    q.add_argument("job")
    args = ap.parse_args(argv)
    if args.cmd == "presets":
        for pid in PR.ORDER:
            x = PR.PRESETS[pid]
            print(f"{pid} {x['name']:<15} {'BUILT' if pid in PR.BUILT else 'plan '} {x['len_s'][0]}-{x['len_s'][1]} s  "
                  f"{x['family']}  <- {', '.join(r.split()[0] for r in x['refs'])}")
    elif args.cmd == "pick":
        text = Path(args.script).read_text(encoding="utf-8") if args.script else ""
        r = picker.pick(args.title, text, minutes=args.minutes, channel=args.channel)
        print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    elif args.cmd == "contract":
        print(PR.script_contract(args.pid))
    elif args.cmd == "plan":
        r = PL.plan_job(args.job, preset=args.preset, title=args.title)
        print(json.dumps({"preset": r["preset"], "validation": r["validation"],
                          "slots": [(s["slot"], s["device"], s["t"]) for s in r["slots"]]}, indent=1))
    elif args.cmd == "qc":
        from . import qc
        job = Path(args.job)
        mp4 = sorted(job.glob("intro_*.mp4"))[-1]
        plan = json.loads((job / "intro_plan.json").read_text(encoding="utf-8"))
        spec = json.loads((job / "spec.json").read_text(encoding="utf-8"))
        bed = job / "intro_mix.bed.wav"
        rep = qc.check(mp4, plan, spec, bed if bed.exists() else None)
        print(json.dumps(rep, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
