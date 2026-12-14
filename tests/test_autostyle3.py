#!/usr/bin/env python3
"""tests/test_autostyle3.py — ✨ AI Style v3 (autostyle3.py, lookreg/grammar.py, novelty.py, styleframe.py), offline.

    python3 tests/test_autostyle3.py

Grammar integrity (every gene cites a reference, weights sum to 100), the sampler never emits a coupling violation,
seed determinism, d0 / CIEDE2000 maths, T0c, tragedy bans, 3D only behind the switch, cs/pl/de font coverage, the
caption band on rendered sheets, and the offline pipeline end to end. No model calls; output in a temporary folder.
"""
import json
import random
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402

import autostyle3 as a3  # noqa: E402
import novelty as nv  # noqa: E402
import styleframe as sf  # noqa: E402
from lookreg import grammar as gr  # noqa: E402

T = "What Happened To The Fastest Ocean Liner Ever Built?"


def test_grammar():
    assert sum(gr.WEIGHTS.values()) == 100
    for o, genes in gr.GENES.items():
        for gid, g in genes.items():
            assert g["refs"], f"{gid} cites no reference"
            assert g["organ"] == o
    assert len(gr.REF_FP) == 23 and len(gr.PRESET_FP) >= 25 and len(gr.worlds_fp()) == 21


def test_sampler_valid_and_deterministic():
    c = a3.offline_concepts(T)[0]
    ctx = a3.ctx_of(c, T)
    r1 = a3.sample(c, ctx, n=150, seed=5)
    r2 = a3.sample(c, ctx, n=150, seed=5)
    assert r1["cards"] and json.dumps(r1["cards"][0]["genome"], sort_keys=True) == json.dumps(r2["cards"][0]["genome"], sort_keys=True)
    for card in r1["cards"]:
        assert gr.check(card["genome"], ctx)["ok"]
        assert nv.t0(card["genome"])["pass"]
        assert not gr.ids(card["genome"], "threed")              # 3D is an option, never sampled without the switch


def test_tragedy_and_3d():
    c = dict(a3.offline_concepts(T)[0], TONE="tragedy")
    ctx = a3.ctx_of(c, T)
    for card in a3.sample(c, ctx, n=150, seed=2)["cards"]:
        assert not gr.ids(card["genome"]) & gr.TRAGEDY_BANS
    ctx3 = a3.ctx_of(c, T, threed=True)
    assert any(gr.ids(k["genome"], "threed") for k in a3.sample(c, ctx3, n=120, seed=3)["cards"])


def test_maths():
    lab = np.array([[50, 2.6772, -79.7751]]), np.array([[50, 0, -82.7485]])
    assert abs(nv.ciede2000(*lab)[0, 0] - 2.0425) < 1e-3       # Sharma et al. test pair 1
    y11 = gr.REF_FP["y11_inspo"]
    assert nv.d0(y11, y11) == 0.0
    assert nv.t0c(y11)["share"] == 1.0 and not nv.t0c(y11)["pass"]


def test_fonts_cover_cz_pl_de():
    c = a3.offline_concepts(T)[0]
    for k in range(20):
        g = a3.sample(c, a3.ctx_of(c, T), n=60, seed=k, keep=1)["cards"][0]["genome"]
        f = a3.fonts(c, g, random.Random(k))["fonts"]
        assert all(sf.font_probe(x, lang) for x in f.values() for lang in ("cs", "pl", "de")), f


def test_pipeline_offline():
    tmp = Path(tempfile.mkdtemp(prefix="as3_"))
    try:
        r = a3.design(None, T, out_dir=tmp, judge_on=False, critic_on=False, log=lambda *_: None)
        assert not r.get("error"), r
        assert r["gates"]["G6_caption_band"]["pass"] and r["t1"]["pass"]
        p = a3.bind(tmp / "job", r)
        assert json.loads(p.read_text())["auto"]["v"] == 3 and p.name == "auto_style_v3.json"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:                           # noqa: BLE001
                fails += 1
                print("FAIL", name, type(e).__name__, str(e)[:300])
    sys.exit(1 if fails else 0)
