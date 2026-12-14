"""offer_pack.py — the Offer generator: from a creator's instructions to everything an AI-avatar channel needs to sell.

    python offer_pack.py "A Mexican grandmother cooks her mother's recipes — cheap food for big families"
    python offer_pack.py --landing <offer-name>          the Claude Code prompt that builds the landing page

One Claude call reads the instructions next to what 140+ AI-avatar channels really sell (offer/market.json, from the
AI Avatar Library: product types, prices, page counts, guarantees, how they link it) and returns an OFFER PACK:

    ideas          3-4 products, each held against the market (similar offers, their prices)
    names          channel names with a handle and the one line it stands for
    domains        short .com names — checked live (RDAP) whether anyone owns them yet; the creator BUYS one
                   (Vercel: $11.25 a year for a .com, wholesale) and gets a "Buy on Vercel" link for each
    pricing        launch price, bundle, guarantee — with the market's numbers behind them
    funnel         About link, first line of the description, pinned comment, the lines the host says, a free lead magnet
    launch         the order to do it all in

The product itself is then built by offer.py (Build this in the app). The landing page is NOT generated here: the
creator pastes LANDING-PAGE-PROMPT.md into Claude Code, which builds the page in their own project — so they can keep
editing it there and connect it to Vercel and Stripe. offer.py's ready-made site/ is the reference it may start from.
"""

from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import offer as O

HERE = Path(__file__).resolve().parent
MARKET_FILE = HERE / "offer" / "market.json"
_MARKET = None
log = O.log


# ── the market ───────────────────────────────────────────────────────────────────
def market() -> dict:
    global _MARKET
    if _MARKET is None:
        try:
            _MARKET = json.loads(MARKET_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _MARKET = {"examples": []}
    return _MARKET


_STOP = set("a an and the of for to in on with from by at as is are be or your you my our it its this that their "
            "they who what how why old new real everyday channel videos video tips tricks".split())


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in _STOP}


def nearest(text: str, k: int = 10) -> list:
    """The offers whose channel is most like these instructions (keyword overlap on niche, tags, pillars, product)."""
    want = _words(text)
    scored = []
    for ex in market().get("examples") or []:
        hay = _words(" ".join([ex.get("niche", ""), " ".join(ex.get("tags") or []), " ".join(ex.get("pillars") or []),
                               ex.get("product", ""), ex.get("persona", "")]))
        s = len(want & hay)
        if s:
            scored.append((s, ex))
    scored.sort(key=lambda x: -x[0])
    seen, out = set(), []
    for _, ex in scored:
        key = (ex.get("channel"), ex.get("product"))
        if key in seen:
            continue
        seen.add(key)
        out.append(ex)
        if len(out) >= k:
            break
    return out


def brief(text: str) -> str:
    """What the market says, for a prompt: the aggregates, then the offers nearest to this channel."""
    m = market()
    if not m.get("examples"):
        return "(no market data)"
    pr = "; ".join(f"{t}: median ${v['median']:.0f} (most ${v['p25']:.0f}–${v['p75']:.0f}, n={v['n']})"
                   for t, v in (m.get("price_usd_by_type") or {}).items())
    pg = "; ".join(f"{t}: median {v['median']:.0f} pages ({v['p25']}–{v['p75']})"
                   for t, v in (m.get("pages_by_type") or {}).items())
    sh = m.get("share") or {}
    lines = [
        f"WHAT AI-AVATAR CHANNELS SELL — {m.get('offers')} offers from {m.get('channels_selling')} of "
        f"{m.get('channels_seen')} channels ({m.get('source')}, {m.get('made')}):",
        "- types: " + ", ".join(f"{t} {n}" for t, n in m.get("types") or []),
        "- prices (USD): " + pr,
        "- size: " + pg,
        "- platforms: " + ", ".join(f"{p} {n}" for p, n in (m.get("platforms") or [])[:6]),
        "- guarantee days: " + ", ".join(f"{d} days × {n}" for d, n in (m.get("guarantee_days") or [])[:4]),
        f"- {int(100 * sh.get('anchor_price', 0))}% show a crossed-out anchor price, {int(100 * sh.get('bundle', 0))}% "
        f"sell a bundle, {int(100 * sh.get('testimonials', 0))}% show testimonials, {int(100 * sh.get('countdown', 0))}% "
        f"run a countdown, only {int(100 * sh.get('ai_disclosure', 0))}% disclose the AI host",
        "- where the link sits: " + ", ".join(f"{e} {n}" for e, n in m.get("links_from") or []),
        "- channels selling 2+ products: " + str(sum(n for k, n in (m.get("offers_per_selling_channel") or [])
                                                  if int(k) >= 2)),
        "", "THE OFFERS NEAREST TO THIS CHANNEL (real, verified):"]
    for ex in nearest(text, 10):
        price = f"${ex['price']:g}" if ex.get("price") else "?"
        if ex.get("anchor"):
            price += f" (anchor ${ex['anchor']:g})"
        lines.append(f"- \"{ex['product']}\" — {ex['type']}, {price}" + (f", {ex['pages']} pages" if ex.get("pages") else "")
                     + f", {ex['platform']}" + (f", {ex['guarantee_days']}-day guarantee" if ex.get("guarantee_days") else "")
                     + f" | channel: {ex['channel']} ({ex['persona']}) — {ex['niche']}"
                     + (f" | funnel: {ex['funnel'][:220]}" if ex.get("funnel") else ""))
    return "\n".join(lines)


# ── domains ─────────────────────────────────────────────────────────────────────
RDAP = {"com": "https://rdap.verisign.com/com/v1/domain/", "net": "https://rdap.verisign.com/net/v1/domain/"}


def domain_free(name: str):
    """True when nobody has registered it (RDAP answers 404), False when taken, None when the check failed."""
    import requests
    name = name.lower().strip()
    tld = name.rsplit(".", 1)[-1]
    url = (RDAP.get(tld) or "https://rdap.org/domain/") + name
    for _ in range(2):
        try:
            r = requests.get(url, timeout=8, headers={"Accept": "application/rdap+json"})
            if r.status_code == 404:
                return True
            if r.status_code == 200:
                return False
        except Exception:                                   # noqa: BLE001
            time.sleep(1)
    return None


def check_domains(names: list) -> list:
    clean = []
    for n in names:
        n = re.sub(r"[^a-z0-9.-]", "", str(n).lower())
        if not n:
            continue
        if "." not in n:
            n += ".com"
        if n not in clean and len(n) <= 40:
            clean.append(n)
    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(domain_free, clean))
    return [{"domain": d, "free": f} for d, f in zip(clean, res)]


PRICE_NOTE = ("a domain is bought, not free: a .com costs $11.25 a year on Vercel (its wholesale price, checked "
              "2026-10-05 at vercel.com/domains/pricing). Buy it on Vercel and it connects to your landing page there "
              "by itself; Cloudflare, Porkbun or Namecheap cost about the same")


def vercel_buy_url(domain: str) -> str:
    """Vercel's domain search for this name: availability, the price, and the buy button."""
    from urllib.parse import quote
    return "https://vercel.com/domains/search?q=" + quote(str(domain or "").strip().lower())


# ── the pack ─────────────────────────────────────────────────────────────────────
PACK_PROMPT = """You are the offer strategist for creators who run YouTube channels with an AI-generated presenter.
Their channel earns from viewers when it sells ONE thing those viewers already want: the finished, written-down
version of what the channel teaches. You have the real market below — use its numbers, and say when you depart.

THE CREATOR'S INSTRUCTIONS:
[INSTRUCTIONS]

THEIR CHANNEL (if any): [CHANNEL]
THE PRESENTER THEY PICKED (only a look — see WHO THE HOST IS): [PRESENTER]
LANGUAGE OF THE CHANNEL: [LANGUAGE]

WHO THE HOST IS — the creator's instructions decide: a woman or a man, their age, where they come from. The presenter
is only a default look: when it contradicts the instructions (they ask for a woman and the presenter is a man, or the
presenter's room has nothing to do with the niche), follow the instructions and leave the presenter out of everything
you write. Only when the instructions don't say does the presenter decide.

[MARKET]

WHAT FRONTIER CAN BUILD AS THE PRODUCT (the "kind" of each idea must be one of these):
[KINDS]
"cookbook" is ONLY for food and cooking (recipes with ingredients and a method). Every other numbered how-to —
repairs, money, gardening, health habits, crafts — is a "lesson-book", even when its pieces are called jobs, fixes
or rules (set "unit" to that word).

RULES — this is a real business, keep it clean:
- The product must be worth its price: complete, ordered, with the numbers and the fixes, built for the day it
  goes wrong. Price it inside the market's band for its type unless you say why.
- Never suggest fake scarcity (resetting countdowns), invented reviews or hiding that the host is AI-generated.
  A launch price with a real end date, a real guarantee, real comments — yes.
- Every line the creator posts must be TRUE of a book Frontier writes: it is written with AI, researched and
  fact-checked, by a channel whose host is an AI character. So never claim the recipes / lessons were cooked,
  tested, tried, used for years or "come from real families", never claim a real person's experience ("in my 40
  years as…") outside the host's in-character lines in the videos, and never promise results. Say what is true:
  every piece in order, the exact amounts, the fixes, fact-checked, the guarantee.
- Channel names: the channel is named after its host, like the AI-avatar channels that sell ("James J. Conner"):
  the full name of a fictional person, believable and easy to say and spell — a woman's name for a woman host, a
  man's name for a man, from the culture and language the host comes from (a Mexican grandmother → "Rosa Delgado").
  If the instructions leave it open, give women's and men's names. Never a famous or real public person's name, never
  a name from the market list above. The product keeps its OWN title — never the host's name.
- Domains: 12 candidates, .com only, short (≤ 20 letters before .com), easy to say aloud in a video, no hyphens, no
  trademarks; mix the book's name, the host's name and the niche.

Return ONE JSON object. KEEP EVERY STRING SHORT — people skim this on a screen; the word limits are hard limits:
{
 "positioning": "one sentence, max 25 words: who buys and why",
 "ideas": [{"kind": "lesson-book | cookbook", "title": "2-6 words", "promise": "max 15 words", "format": "book/cookbook/guide",
            "size": 60, "unit": "lesson/recipe/rule", "price_usd": 29, "who": "max 12 words", "why": "max 15 words",
            "market": "max 20 words — 1-2 similar real offers and their prices", "chapters": ["5-8, 2-5 words each"],
            "mention": "max 25 words, the host's line in a video", "risk": "max 15 words"}],   (3 ideas)
 "names": [{"name": "First Last", "handle": "@firstlast", "gender": "woman | man",
            "why": "max 10 words: who they are — age, work, place"}],                              (5)
 "domains": ["twelve.com", "..."],
 "pricing": {"launch_usd": 29, "regular_usd": 39, "bundle": "max 15 words: a second product + bundle price",
             "guarantee_days": 14, "why": "max 20 words"},
 "funnel": {"about_link": "2-5 words", "description_first_line": "📖 max 15 words : DOMAIN",
            "pinned_comment": "max 40 words", "mention_lines": ["2 lines, max 25 words each, in the host's voice"],
            "lead_magnet": "max 15 words"},
 "launch": ["5-6 steps, max 12 words each"]
}"""


def pack(instructions: str, channel: str = "", presenter: str = "", language: str = "English") -> dict:
    """The whole offer pack for one set of instructions. Saved to offers/_packs/<time>.json."""
    kinds = "\n".join(f"- {k}: {v['label']} (numbered {v['units']}; mentioned in videos the "
                      f"{'page' if v['plug'] == 'page' else 'numbered'} way)" for k, v in O.KINDS.items())
    prompt = (PACK_PROMPT.replace("[INSTRUCTIONS]", (instructions or "").strip()[:3000] or "(none)")
              .replace("[CHANNEL]", channel or "(not given)")
              .replace("[PRESENTER]", O.presenter_text(presenter) or presenter or "(not chosen)")
              .replace("[LANGUAGE]", language or "English")
              .replace("[MARKET]", brief(instructions + " " + channel)).replace("[KINDS]", kinds))
    log("Claude: the offer pack (ideas, names, domains, pricing, funnel)...")
    got = O.ask(prompt, max_tokens=12000)
    for it in got.get("ideas") or []:
        if isinstance(it, dict):
            it["kind"] = it.get("kind") if it.get("kind") in O.KINDS else "lesson-book"
    names = []
    for n in got.get("names") or []:                        # people: the build makes the picked one the book's host
        if isinstance(n, dict) and str(n.get("name") or "").strip():
            n["gender"] = O.gender_word(n.get("gender"))
            if not str(n.get("handle") or "").strip():
                n["handle"] = "@" + re.sub(r"[^a-z0-9]", "", O.ascii_fold(n["name"]).lower())
            names.append(n)
    got["names"] = names
    log(f"checking {len(got.get('domains') or [])} domains (RDAP)...")
    checked = check_domains(got.get("domains") or [])
    got["domains"] = checked
    for x in got["domains"]:
        x["buy"] = vercel_buy_url(x["domain"])
    got["domain_price"] = PRICE_NOTE
    got["similar"] = nearest(instructions + " " + channel, 8)
    got["market_summary"] = {k: market().get(k) for k in ("channels_seen", "channels_selling", "offers",
                                                           "price_usd_by_type", "made")}
    got["asked"] = {"instructions": instructions, "channel": channel, "presenter": presenter, "language": language}
    d = O.root() / "_packs"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    f.write_text(json.dumps(got, indent=2, ensure_ascii=False), encoding="utf-8")
    got["file"] = str(f)
    free = sum(1 for x in checked if x["free"])
    log(f"offer pack: {len(got.get('ideas') or [])} ideas, {len(got.get('names') or [])} names, {free} domains nobody owns yet -> {f}")
    return got


# ── the landing page prompt for Claude Code ─────────────────────────────────────
LANDING_PROMPT = """# Build my landing page — {title}

You are building the sales page for my digital product. Everything you need is below and in the folder
`{folder}` (read the files I point to; don't invent product facts — if something is missing, ask me).

## The product
- **{title}** — {subtitle}
- What it is: {size_line}, PDF ({pages_line}). Kind: {kind}.
- Promise: {promise}
- Host: {host} — an **AI-generated character** (the page must say so plainly, in the About section and the footer).
- Price: {price_line}. Guarantee: {guarantee} days, money back, no questions.
- My YouTube channel: {youtube}
- My domain: {domain_line}
- Seller (legal name and country, for the footer and the terms): {seller}
- Support email: {support}

## Files to use (all in `{folder}`)
- `offer.json` — the plan: every {unit} title by chapter, the persona, the prices, the colours (theme).
- `copy.json` — the sales copy already written for this product: ticker, hero paragraph, the five parts, what makes it
  different, the arithmetic, outcomes, the host's story, about, who it is for / not for, the FAQ, the closing. Use it
  as the first draft of every section — improve the wording if you like, never the facts.
- `build/covers/volume-1.png` — the cover; `build/cards/NNN.png` — one drawing per {unit} (show 6 of them);
  `build/pages/*.png` — sample pages; `art/portrait.png` — the host's portrait.
- `product/*.pdf` — what buyers download. **Never put these in a public folder of the site.**
- `site/` — a working reference build of this page (static HTML + Vercel functions for Stripe). You may start from it
  or build fresh; keep its checkout and download logic if you build fresh.

## The page (one long, calm page — in this order)
1. A one-line ticker: {units_word}, price, guarantee. 2. Nav + one "Get the book" button. 3. Hero: the cover(s), the
title, the subtitle, the host's quote, one paragraph of what's inside, three proof chips, the buy box (price, what
they get, guarantee, "pay once · no subscription", card/Apple Pay/Google Pay via Stripe). 4. A stats band. 5. What
the book is FOR, and the five parts of every {unit}. 6. What makes it different. 7. The arithmetic (only if copy.json
has it). 8. What you'll be able to do. 9. The chapters. 10. Six drawings + sample pages. 11. The host's story.
12. Who's talking + the AI disclosure. 13. Every {unit} title. 14. Real comments from my channel (only if I give you
some, word for word — otherwise leave the section out). 15. Who it's for / not for. 16. FAQ. 17. Closing + buy box.
18. Footer: Terms · Privacy · Refund · Contact · YouTube, the AI line, my legal name and country.
Look: warm paper background, dark ink, one accent colour from offer.json's theme, a slab serif for headings and a book
serif for text, generous spacing, mobile first (a sticky price bar at the bottom on phones). No stock photos, no
emoji, no gradients.

## Checkout and delivery (Stripe + Vercel)
- A serverless function `/api/checkout` creates a Stripe Checkout Session (mode payment, the price in cents from the
  config, `success_url = <the request's own origin>/thanks?session_id={{CHECKOUT_SESSION_ID}}` so it works on the
  vercel.app preview and on {domain} alike) and redirects to it. The secret
  key comes ONLY from the environment variable `STRIPE_SECRET_KEY` — never in code, never in a file.
- Pass the video number from short links (`/007` → `?utm_campaign=007`) into the session's metadata, so I see in
  Stripe which video sold each copy. Add a redirect rule for `/:n(\\d{{1,4}})`.
- `/thanks` calls `/api/download?session_id=…`, which asks Stripe whether the session is paid and only then returns
  the download links. The PDFs live under an unguessable folder (or private storage) — never linked anywhere else.
  Vercel functions can't stream files over 4.5 MB, so link to the file, don't pipe it.
- Legal pages: Terms of Sale, Privacy, Refund — plain, honest templates with my seller details.

## Rules that are never bent
- No fake scarcity (no countdown that resets), no invented reviews, ratings or sales numbers. A launch price with a
  real end date is fine if the checkout really charges the full price after it.
- The AI disclosure stays on the page. The refund promise is honoured.

## Then help me launch
1. Run it locally and show me the page on desktop and phone sizes.
2. Deploy to Vercel (`npx vercel`, then `vercel --prod`). Tell me to run `vercel env add STRIPE_SECRET_KEY production`
   myself and paste my Stripe key there — never ask me for the key in the chat.
3. Connect my domain {domain_name} in Vercel (Project → Settings → Domains) and tell me the DNS records if it is elsewhere.
4. Walk me through a test purchase with Stripe's test card 4242 4242 4242 4242, then going live.
"""


def landing_prompt(slug: str) -> Path:
    """LANDING-PAGE-PROMPT.md — paste it into Claude Code (opened in any folder) and it builds the page."""
    o = O.load(slug)
    f = O.folder(slug)
    p = o.get("product") or {}
    kd = O.kind_of(o)
    pr = o.get("pricing") or {}
    cur = pr.get("currency", "usd")
    total = sum(1 for _ in O.plan_lessons(o))
    unit = str(p.get("unit") or kd["unit"])
    units = str(p.get("units") or kd["units"])
    pages = [v for k, v in (o.get("pages") or {}).items() if "Cheat Sheet" not in k]
    price_line = O.money(pr.get("single", 3800), cur) + (
        f" a volume, {O.money(pr['bundle'], cur)} for all" if pr.get("bundle") and len(o.get("volumes") or []) > 1 else "")
    text = LANDING_PROMPT.format(
        title=O._title_case(p.get("title") or slug), subtitle=p.get("subtitle") or "", folder=str(f),
        size_line=f"{total} {units}", pages_line=(f"{pages[0]} pages" if pages else "pages not built yet"),
        kind=kd["label"], promise=p.get("promise") or "", host=(o.get("persona") or {}).get("name") or "the host",
        price_line=price_line, guarantee=pr.get("guarantee_days", 14),
        youtube=(o.get("site") or {}).get("youtube") or (o.get("channel") or {}).get("url") or "(add it)",
        domain=O.site_domain(o) or "YOUR-DOMAIN.com",
        domain_line=O.site_domain(o) or "(not chosen yet — pick one from the offer pack; until then use YOUR-DOMAIN.com)",
        domain_name=O.site_domain(o) or "(once I've bought it)",
        seller=", ".join(x for x in [(o.get("seller") or {}).get("name"), (o.get("seller") or {}).get("country")] if x)
        or "(tell Claude your legal name and country)",
        support=(o.get("site") or {}).get("support_email") or "(add one)",
        unit=unit, units_word=f"{total} {units}")
    lang = str(o.get("language") or "").strip()
    if lang and lang.lower() != "english":
        text += (f"\n## Language\nEverything a visitor reads on the page — every heading, button, FAQ answer, the legal "
                 f"pages and the checkout's product name — is in {lang}, written as a native speaker would. copy.json "
                 f"is already in {lang}; the reference site/ may still carry English template words: translate them.\n")
    out = f / "LANDING-PAGE-PROMPT.md"
    out.write_text(text, encoding="utf-8")
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="The offer generator: ideas, names, domains, pricing, funnel.")
    ap.add_argument("instructions", nargs="?", default="")
    ap.add_argument("--channel", default="")
    ap.add_argument("--presenter", default="")
    ap.add_argument("--landing", default="", help="write LANDING-PAGE-PROMPT.md for this offer")
    a = ap.parse_args()
    if a.landing:
        print(landing_prompt(a.landing))
    elif a.instructions or a.channel:
        print(json.dumps(pack(a.instructions, a.channel, a.presenter), indent=2, ensure_ascii=False)[:6000])
    else:
        print(brief(""))
