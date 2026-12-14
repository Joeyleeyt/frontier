"""studio_v6_api.py — the Studio's engine-v6 routes (UI + voice row of ENGINE_V6.md). Read-only, nothing here spends money.

    GET /api/v6/estimates[?refresh=1]   rendertime.estimates(): measured render minutes per style, family and 3D
    GET /api/v6/voices/openrouter       ElevenLabs v4 through OpenRouter: key there?, model, price, the 21 voices
    GET /api/v6/makestyle               what the "Make your own style" page needs: the Frontier folder, whether the
                                        `claude` command and the style copier are installed, how many own styles exist

Registered from app.py next to the other Studio APIs (see ~/frontier_refs/v6/HOOKS/ui.md):
    import studio_v6_api; studio_v6_api.register(app)
Like stylecopy_api, every route refuses a request that came in over loopback naming another host (DNS rebinding).
Never returns a key's value — only whether one is set.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from flask import Blueprint, jsonify, request

bp = Blueprint("studio_v6", __name__)
HERE = Path(__file__).resolve().parent
_LOOPBACK = ("127.0.0.1", "localhost", "::1")


def register(app, **ctx) -> None:                                 # noqa: ARG001 - same call shape as the other APIs
    app.register_blueprint(bp)


def _host_ok() -> bool:
    addr = request.remote_addr or ""
    if not (addr.startswith("127.") or addr in ("::1", "::ffff:127.0.0.1")):
        return True
    host = (request.host or "").strip().lower()
    name = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
    if name in _LOOPBACK or name.endswith(".localhost"):
        return True
    extra = {x.strip().lower() for x in (os.environ.get("FRONTIER_TRUSTED_HOSTS") or "").split(",") if x.strip()}
    return name in extra


@bp.before_request
def _guard():
    if not _host_ok():
        return jsonify(error="Frontier only answers on this computer's own address (127.0.0.1 or localhost)."), 403
    return None


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/api/v6/estimates")
def estimates():
    import rendertime
    refresh = (request.args.get("refresh") or "") in ("1", "true", "yes")
    try:
        return _no_store(jsonify(rendertime.estimates(refresh=refresh)))
    except Exception as e:                                       # noqa: BLE001 - the page keeps its render_x guess
        return _no_store(jsonify(error=str(e)[:200], styles={}, families={}, threed={})), 200


@bp.get("/api/v6/voices/openrouter")
def openrouter_voices():
    import voices_openrouter as vor
    a = request.args
    lib = vor.library(a.get("search") or "", a.get("gender") or "")
    return _no_store(jsonify(ok=vor.available(), key=vor.KEY_NAME, model=vor.MODEL, per_min=vor.PER_MIN,
                             default=vor.DEFAULT_VOICE, voices=lib["voices"],
                             why="" if vor.available() else
                             f"Add {vor.KEY_NAME} to .env (openrouter.ai → Keys) — or put the key in "
                             f"~/.frontier/keys/openrouter.key."))


def _own_styles() -> int:
    """The styles the Styles page lists under "Your styles": the ones a style copy made (`copied` in the catalogue)."""
    try:
        import styles
        return sum(1 for c in styles.catalogue() if c.get("copied"))
    except Exception:                                            # noqa: BLE001
        return 0


def _ai_style() -> str:
    """The style the ✨ AI Style entry runs on (catalogue's auto_style), 'documentary' when unknown."""
    try:
        import styles
        return next((c["name"] for c in styles.catalogue() if c.get("auto_style")), "documentary")
    except Exception:                                            # noqa: BLE001
        return "documentary"


@bp.get("/api/v6/makestyle")
def makestyle():
    return _no_store(jsonify(
        folder=str(HERE),
        ai_style=_ai_style(),
        claude_cli=bool(shutil.which("claude")),
        copier=(HERE / "stylecopy").is_dir() and (HERE / "stylecopy_api.py").exists(),
        guide=(HERE / "CLAUDE.md").exists(),
        own_styles=_own_styles(),
    ))
