"""lookreg.footage — per-title footage QUALITY (owned by the footage workstream). Stdlib only.

Not a menu of looks: how strict the real YouTube footage of one title is (resolution floor per kind, burned-in
text) and what it should show (brief, editing taste, the title's own original-footage channels). adapt(genome,
lang) returns {"youtube": {...}} — the brain MERGES it into the base style's look.youtube key by key (dict.update;
window_s / candidates / sources of the base stay). youtube.py reads every key per call (settings(engine, style)),
never through its process-global _PREFER, so two jobs in one process cannot mix.

    genome.analysis.footage_reality  modern | mixed | archive | scarce   -> POLICIES id (or genome.footage.policy)
    genome.footage.min_height        480 | 720 | 1080 -> the modern floor (archive floor = min(policy, modern))
    genome.footage.brief / pick_taste / official [channel names] / strict_text (default true)

look.youtube keys (youtube._quality): min_height {"modern", "archive"}, strict_text, text_check, band_zoom, brief,
pick_taste, official_extra, rewatch_flagless, flagless_small, policy (logged only). Each absent = today's path.

Status gate (SPEC 7.6): a policy is used only when it is approved (else hd_mixed, or — when nothing is approved — a
documentary-tier draft); the genome's own min_height / strict_text overrides only when that KEYS entry is approved.
Every fallback is noted in NOTES (the brain may log them).
"""
import re

from .common import entry

VERSION = "1.1-footage"
NOTES: list = []          # status-gate fallbacks of the last adapt() calls (newest last, at most 20)

KEYS = {
    "min_height": entry("resolution floor for picked clips (480 | 720 | 1080), achievable for the era",
                        params={"choices": [480, 720, 1080]}),
    "brief": entry("one or two sentences: what the real footage must show (era, place, kind)", status="approved"),
    "pick_taste": entry("wide vs close, people vs places, motion — how to choose between good clips",
                        status="approved"),
    "official_extra": entry("channel names to prefer for this title (official archives, agencies)",
                            status="approved"),
    "strict_text": entry("reject clips with burned-in text / subtitles more strictly", params={"default": True}),
    "policy": entry("one of POLICIES: the quality policy for this title (else chosen from footage_reality)",
                    status="approved"),
}
# Quality policies (genome.footage.policy, else footage_reality). Floors are YouTube's QUALITY LABEL of the source
# (max(h, w*9/16) of the download: a 2.39 1920x804 film is "1080p"); a crop (logo, subtitle band) may cost at most
# 25 % of the source's own 16:9 picture (40 % for archive); a video under 480 lines is used only where a stretch
# has nothing sharper; the fx workstream rescues soft archive (eff_h < 720) with its treatments. A "news" shot
# dated before 2005 is judged as archive. Strict text everywhere: subtitles, name
# captions, tickers and banners are cropped away (<= 1.3x) or the shot is dropped (measured on two shipped jobs:
# 22 of 24 acted on were real burned-in text).
POLICIES = {
    "broadcast_hd": entry(
        "modern subject with plenty of HD uploads (company, product, recent event): 1080p sources for modern "
        "shots, 480 for archive", fits=["tech", "business", "internet", "finance_scandal", "sports", "science",
                                        "space", "health", "gaming", "culture", "politics", "nature"],
        params={"min_height": {"modern": 1080, "archive": 480}, "strict_text": True, "reality": ["modern"]}),
    "hd_mixed": entry(
        "today plus some history: 720p or better for modern footage, 480 for archive film and TV",
        params={"min_height": {"modern": 720, "archive": 480}, "strict_text": True, "reality": ["mixed"]},
        status="approved"),
    "archive_era": entry(
        "a story told with archive film and TV (before ~1995): modern inserts 720p+, archive 480 lines and up, a "
        "360-line upload only where a stretch has nothing sharper (soft film is rescued by the fx treatments)",
        fits=["history_modern", "history_old", "war", "espionage", "disaster", "biography", "mystery"],
        params={"min_height": {"modern": 720, "archive": 360}, "strict_text": True, "reality": ["archive"]}),
    "scarce": entry(
        "closed country or rare footage (North Korea, regimes, true crime): 480 lines and up, a 360-line upload "
        "only where a stretch has nothing sharper; still no burned-in text; old shot logs keep their corner-logo "
        "shots for the pixel check",
        fits=["regime", "geopolitics", "true_crime", "crime_org", "espionage"],
        params={"min_height": {"modern": 480, "archive": 360}, "strict_text": True, "flagless_small": True,
                "reality": ["scarce"]}),
}
REAL_SHARES = {      # genome.footage.real_share = params.share (real / (real + AI) picture seconds, SPEC 7.8)
    "s100": entry("real footage only (NK, politics, true crime)", params={"share": 1.0}, status="approved"),
    "s90": entry("almost all real; AI only where nothing exists", params={"share": 0.9}, status="approved"),
    "s80": entry("mostly real", params={"share": 0.8}, status="approved"),
    "s70": entry("real-led with AI period reconstructions", avoid=["true_crime", "politics", "regime"],
                 params={"share": 0.7}, status="approved"),
    "s50": entry("half AI reconstructions — only for eras with no footage (history_old)", fits=["history_old"],
                 avoid=["true_crime", "politics", "regime", "tragedy"], params={"share": 0.5}, status="approved"),
}

REGISTRY = {"keys": KEYS, "real_shares": REAL_SHARES, "policies": POLICIES}
FROZEN = {"keys": ["min_height", "brief", "pick_taste", "official_extra", "strict_text"],
          "real_shares": ["s100", "s90", "s80", "s70", "s50"]}
_BY_REALITY = {r: pid for pid, e in POLICIES.items() for r in e["params"].get("reality", [])}


def _text(v, n: int) -> str:
    """One clean line for a prompt: no control characters, no runaway length."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(v or ""))).strip()[:n]


def _note(msg: str) -> None:
    NOTES.append(msg)
    del NOTES[:-20]


def _allowed(axis: dict) -> dict:
    """The entries of one axis the brain may use (SPEC 7.6): approved ones; when none is approved yet, the
    documentary-tier drafts."""
    ok = {k: v for k, v in axis.items() if v.get("status") == "approved"}
    return ok or {k: v for k, v in axis.items() if v.get("tier", "documentary") == "documentary"}


def _key_ok(key: str) -> bool:
    """A genome override of a look key (min_height, strict_text) counts only when that KEYS entry is approved."""
    return (KEYS.get(key) or {}).get("status") == "approved"


def policy_for(genome: dict) -> str:
    """The POLICIES id for a genome: genome.footage.policy when valid, else by analysis.footage_reality, else by
    tags (regime / true crime -> scarce), else hd_mixed — and only an id the status gate allows: a draft policy
    falls back to hd_mixed (or, when nothing is approved, stays as a documentary-tier draft), noted in NOTES."""
    g = genome if isinstance(genome, dict) else {}
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    ana = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    reality = str(ana.get("footage_reality") or "").strip().lower()
    tags = {str(t).lower() for t in (ana.get("genre") or []) if t} if isinstance(ana.get("genre"), (list, tuple)) else set()
    if foot.get("policy") in POLICIES:
        want = foot["policy"]
    elif reality in _BY_REALITY:
        want = _BY_REALITY[reality]
    elif tags & {"regime", "true_crime", "crime_org"}:
        want = "scarce"
    else:
        want = "hd_mixed"
    ok = _allowed(POLICIES)
    if want in ok:
        if POLICIES[want].get("status") != "approved":
            _note(f"footage policy {want}: draft used (nothing approved yet)")
        return want
    fall = "hd_mixed" if "hd_mixed" in ok else next(iter(ok), "hd_mixed")
    _note(f"footage policy {want} is {POLICIES[want].get('status')} -> {fall}")
    return fall


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"youtube": {...}}: the quality policy's floors + strict text, the genome's own floor
    (footage.min_height = the MODERN floor; the archive floor never above it), brief, pick_taste and official
    channels. {} when the genome says nothing about footage (today's footage path)."""
    g = genome if isinstance(genome, dict) else {}
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    ana = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    if not foot and not ana:
        return {}
    pid = policy_for(g)
    p = POLICIES[pid]["params"]
    floors = dict(p["min_height"])
    try:
        mh = int(foot.get("min_height") or 0)
    except (TypeError, ValueError):
        mh = 0
    if mh in (360, 480, 720, 1080):
        if _key_ok("min_height"):
            floors["modern"] = mh
            floors["archive"] = min(floors["archive"], mh)
        elif mh != floors["modern"]:
            _note(f"footage min_height {mh} ignored (key {KEYS['min_height']['status']}) -> policy {pid} floors")
    # Robin 2026-10-03: "text na tom yt footage nesmí být" — no burned-in text (subtitles, captions, lower thirds,
    # lettered bugs) on YouTube footage, ever: strict on every policy, and a genome can't switch it off.
    strict = True
    if foot.get("strict_text") is False:
        _note("footage strict_text false ignored: burned-in text is never allowed on YouTube footage")
    yt = {"min_height": floors, "strict_text": strict, "policy": pid}
    if p.get("flagless_small"):
        yt["flagless_small"] = True
    brief = _text(foot.get("brief"), 400)
    taste = _text(foot.get("pick_taste"), 300)
    off = foot.get("official") if foot.get("official") is not None else foot.get("official_extra")
    seen = {}
    for x in off if isinstance(off, (list, tuple)) else []:
        n = _text(x, 60) if isinstance(x, str) else ""       # a channel name is a string; 5 or None is not
        if n:
            seen.setdefault(n.lower(), n)                   # one entry per channel whatever its case, first spelling
    names = list(seen.values())[:8]
    if brief:
        yt["brief"] = brief
    if taste:
        yt["pick_taste"] = taste
    if names:
        yt["official_extra"] = names
    return {"youtube": yt}


# Orchestrator approvals 2026-10-03 18:40: the review's policy blockers B2 (label height max(min(w,h), max*9/16) so
# 2.39/1.85 Full HD passes the 1080 floor) and B3 (sharp-first video floor, 360 only where nothing >= 480 exists) are
# fixed and tested (build/footage/LOG.md F3, fix/t_res.py, tests/t_fetch2.py).
for _k in ("broadcast_hd", "archive_era", "scarce"):
    if _k in POLICIES:
        POLICIES[_k]["status"] = "approved"
for _k in ("min_height", "strict_text"):
    if _k in KEYS:
        KEYS[_k]["status"] = "approved"
