"""ideation_nexlev.py — Ideation's research through NexLev's MCP server (nexlev.py), in the shapes ideation.py reads.

ideation.Research asks Algrow first and this when Algrow has no key, no credit, a used-up day or an outage — or this
first with YT_DATA_PROVIDER=nexlev (Models & Keys → YouTube data). Robin 2026-10-22: "přidej nexlev mcp jako
alternativu na algrow".

    Source(ideation).resolve(link)                    → the channel's UC id
    Source(ideation).about(cid)                       → ideation.about()'s dict          youtube_channel_about
    Source(ideation).channel_videos(cid, limit)       → [{id, t, v, d, s}], newest first youtube_channel_videos
    Source(ideation).english_niche(queries, exclude)  → the niche on English YouTube, with outlier scores
                                                        search_youtube_suggested_videos (+ faceless_outliers_videos
                                                        when that finds little)
    Source(ideation).niche_search(cid)                → the same, searched with the channel's own niche words
    Source(ideation).other_niches()                   → this month's biggest outliers anywhere, read once a day

No channel_ideas and no ingest: FORMATS / SUBJECTS are Algrow's own rows. Source takes the ideation module that is
running — a scan runs as `python ideation.py scan …` (__main__), and a second copy of ideation imported here would
raise errors the scan's own `except SourceError` never catches.
"""

from __future__ import annotations

import datetime as _dt
import re
import time

import nexlev

PAGE = 30                    # youtube_channel_videos answers about 30 uploads a page
MAX_PAGES = 6
KINDS = {"auth": "auth", "none": "auth", "quota": "daily_limit", "not_found": "not_found", "down": "down"}


class Source:
    """NexLev as one of ideation.Research's sources."""

    def __init__(self, idea):
        self.I = idea

    def _err(self, msg: str, kind: str):
        e = self.I.SourceError(msg if msg.startswith("NexLev") else f"NexLev: {msg}", kind=kind)
        e.source = "nexlev"
        return e

    def _call(self, fn, *a, **k):
        try:
            return fn(*a, **k)
        except nexlev.NotConnected as e:
            raise self._err(str(e), "auth") from None
        except nexlev.NexlevError as e:
            raise self._err(str(e), KINDS.get(e.kind, "error")) from None

    def _row(self, v: dict) -> dict:
        """nexlev.video_row → the row ideation's niche lists use (its _video_row)."""
        return {"id": v["id"], "t": v["title"][:200], "ch": (v.get("channel") or "")[:80], "cid": v.get("cid") or "",
                "v": int(v.get("views") or 0), "o": round(float(v.get("x") or 0), 1), "d": v.get("date") or "",
                "subs": int(v.get("subs") or 0), "s": int(v.get("duration") or 0)}

    def _junk(self, r: dict) -> bool:
        I = self.I
        return bool(I._JUNK_TITLE.search(r["t"]) or I._JUNK_CHANNEL.search(r["ch"]))

    # ── the channel ────────────────────────────────────────────────────────────────────────────
    def resolve(self, link: str) -> str:
        import ytdata
        try:
            ident = ytdata.resolve(link)
        except ytdata.DataError as e:
            raise self._err(str(e), "not_found") from None
        if ident.get("uc"):
            return ident["uc"]
        if not ident.get("handle"):
            raise self._err("Couldn't find that channel — paste its link (youtube.com/@name).", "not_found")
        return self._call(nexlev.about, ident["handle"])["uc"]

    def about(self, cid: str) -> dict:
        a = self._call(nexlev.about, cid)
        views, n = a.get("views"), a.get("video_count")
        out = {"id": cid, "title": a["title"], "handle": a["handle"], "avatar": self.I._https(a["avatar"]),
               "url": f"https://www.youtube.com/channel/{cid}", "subs": a["subs"], "views": views, "videos": n,
               "avg_views": int(views / n) if views and n else None, "country": a["country"], "joined": a["joined"],
               "description": re.sub(r"\s+", " ", a["description"])[:500],
               "keywords": " ".join(a["keywords"])[:240], "about_at": time.time()}
        # what NexLev doesn't say (the default language, topics) keeps what an earlier read found
        return {k: v for k, v in out.items() if v not in (None, "")}

    def channel_videos(self, cid: str, limit: int = 2000) -> list:
        """Newest first, up to MAX_PAGES pages (~180 uploads): enough for the hits, the flops and the newest."""
        pages = max(1, min(MAX_PAGES, -(-int(limit) // PAGE)))
        out = []
        for v in self._call(nexlev.videos, cid, pages):
            if v.get("short") or not v.get("title") or (v.get("duration") is not None and v["duration"] < 70):
                continue
            out.append({"id": v["id"], "t": v["title"][:200], "v": int(v.get("views") or 0), "d": v.get("date") or "",
                        "s": int(v.get("duration") or 0)})
        return out

    # ── the niche ──────────────────────────────────────────────────────────────────────────────
    def _search(self, query: str, since: str, say, faceless: bool = False) -> list:
        if faceless:
            got = self._call(nexlev.ask, "faceless_outliers_videos", {
                "query": query, "videoType": "long", "minUploadDate": since, "minDuration": 180,
                "sortBy": "outlierScore", "sortDirection": "desc", "limit": 50}, 90)
            return [r for r in (nexlev.video_row(x) for x in nexlev._rows(got)) if r]
        return self._call(nexlev.suggested, query=query, isShorts=False, minDuration=180, minPublishDate=since,
                          sortBy="outlierScore", sortOrder="desc", limit=50)

    def english_niche(self, queries: list, exclude: set, say=print) -> list:
        """The niche on English-language YouTube, whatever language the channel speaks: NexLev's catalogue of the
        videos YouTube suggests, one search per English query, last 12 months, English titles only, no sport or
        streams — each with its outlier score. Faceless outliers fill in when that finds fewer than ten."""
        I = self.I
        since = (_dt.date.today() - _dt.timedelta(days=365)).isoformat()
        rows, seen = [], set()
        qs = [q for q in (queries or []) if str(q).strip()][:5]

        def add(got, q):
            for v in got:
                if v.get("short"):
                    continue
                r = self._row(v)
                r["sim"], r["q"] = 0, q
                if r["id"] in seen or r["cid"] in exclude or I._ascii_share(r["t"]) < 0.97 or self._junk(r):
                    continue
                if (r["d"] and r["d"] < since) or (r["s"] and r["s"] < 180):
                    continue                                 # the filters again, here: a renamed one is ignored there
                seen.add(r["id"])
                rows.append(r)

        stopped = False
        for q in qs:
            try:
                add(self._search(q, since, say), q)
            except I.SourceError as ex:
                if ex.kind in ("auth", "daily_limit") and not rows:
                    raise
                say(f"  (NexLev search “{q}” skipped: {ex})")
                if ex.kind in ("auth", "daily_limit"):
                    stopped = True
                    break
        if qs and not stopped and len(rows) < 10 and nexlev.has("faceless_outliers_videos") is not False:
            try:
                add(self._search(qs[0], since, say, faceless=True), qs[0])
            except I.SourceError as ex:
                say(f"  (NexLev's faceless outliers skipped: {ex})")
        for r in rows:
            dd = I._date(r.get("d") or "")
            r["recent"] = bool(dd and (_dt.date.today() - dd).days <= 90)
        return rows

    def niche_search(self, cid: str) -> list:
        """Videos like the channel's own from the last 90 days, searched with its niche (the English brief's core,
        else its own keywords) — NexLev has no search seeded with the channel itself."""
        m = self.I.meta(cid)
        words = [str((m.get("niche") or {}).get("core_short") or "").strip()]
        words += [w.strip('" ') for w in re.findall(r'"[^"]+"|\S+', str(m.get("keywords") or ""))]
        words = [w for w in dict.fromkeys(words) if len(w) >= 3][:2]
        since = (_dt.date.today() - _dt.timedelta(days=90)).isoformat()
        rows, seen = [], set()
        for q in words:
            try:
                got = self._search(q, since, print)
            except self.I.SourceError as ex:
                if ex.kind in ("auth", "daily_limit") and not rows:
                    raise
                continue
            for v in got:
                r = self._row(v)
                if v.get("short") or r["id"] in seen or r["cid"] == cid:
                    continue
                seen.add(r["id"])
                r["sim"] = 0
                rows.append(r)
        return rows

    def other_niches(self) -> list:
        """This month's biggest outliers anywhere on YouTube (long, 300k+ views, 8–120 min, channels of 20k+), minus
        what no channel could borrow a title shape from — the same for every channel, read once a day and kept."""
        I = self.I
        f = I.OTHER_DIR / f"{I.today()}.nexlev.json"
        got = I._read_json(f, None)
        if isinstance(got, list):
            return got
        since = (_dt.date.today() - _dt.timedelta(days=30)).isoformat()
        rows, seen_ch = [], set()
        for page in (1, 2):
            try:
                vids = self._call(nexlev.suggested, isShorts=False, minViews=300000, minDuration=480, maxDuration=7200,
                                  minSubscriberCount=20000, minPublishDate=since, sortBy="outlierScore",
                                  sortOrder="desc", limit=100, page=page)
            except I.SourceError:
                if page == 1:
                    raise
                break
            for v in vids:
                if v.get("short"):
                    continue
                r = self._row(v)
                if self._junk(r) or I._latin_share(r["t"]) < 0.6:
                    continue
                if r["v"] < 300000 or (r["s"] and not 480 <= r["s"] <= 7200) or (r["subs"] and r["subs"] < 20000) \
                        or (r["d"] and r["d"] < since):
                    continue                                 # the filters again, here: a renamed one is ignored there
                who = r["cid"] or r["ch"]
                if who in seen_ch:
                    continue
                seen_ch.add(who)
                rows.append(r)
            if len(vids) < 100:
                break
        rows.sort(key=lambda r: -r["o"])
        rows = rows[:60]
        I._write_json(f, rows)
        return rows
