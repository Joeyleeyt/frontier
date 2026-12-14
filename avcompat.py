"""avcompat.py — PyAV's av.open() without the keywords a newer PyAV no longer takes.

faster-whisper (audio.decode_audio) opens every file with av.open(..., metadata_errors="ignore"). A fresh install picks
the newest PyAV, which dropped metadata_errors / metadata_encoding, so on the packaged Frontier's own Python (Mac mini,
2026-10-16) every transcription stopped with "open() got an unexpected keyword argument 'metadata_errors'" — a short's
Presenter step, subtitles, a voiceover you bring. Imported once per process, this wraps av.open: a call PyAV refuses
for one of those keywords is made again without them. Any other error, and every PyAV that takes them, is untouched.
"""
from __future__ import annotations

_DROPPABLE = ("metadata_errors", "metadata_encoding")


def patch() -> bool:
    """Wrap av.open once (idempotent). False when PyAV is not installed."""
    try:
        import av
    except Exception:                                            # noqa: BLE001 - no PyAV: nothing to fix
        return False
    if getattr(av.open, "_frontier_compat", False):
        return True
    orig = av.open

    def open_(*args, **kw):
        try:
            return orig(*args, **kw)
        except TypeError as e:
            if not any(k in kw and k in str(e) for k in _DROPPABLE):
                raise
            return orig(*args, **{k: v for k, v in kw.items() if k not in _DROPPABLE})

    open_._frontier_compat = True
    open_.__wrapped__ = orig
    av.open = open_
    return True


patch()
