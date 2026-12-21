"""mysteryweb — the Mystery Engine page (Studio → Mystery Engine) and what runs behind it (2026-12-21).

The MYSTERY engine is a beta that is NOT part of this code: it lives on the helper's volume at /data/mystery and stays
there. This package only runs it.

    paths.py    the folders and the few rules about who writes where
    api.py      the page's routes. On the main machine they are passed to the helper; on the helper they answer
    broker.py   (helper, the app's user) the two things that need a key: the voice take and YouTube downloads
    runner.py   (helper, a user of its own, `mystery`) takes the next film and directs it with Claude Code
    kit/        the small tools and the brief the director gets in its workspace

Why a user of its own: the director reads web pages and runs its own code. It cannot read the app's .env, the YouTube
cookies or the voice key; it asks broker.py for a take or a clip and gets the file back.
"""
