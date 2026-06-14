"""Stable per-song identifiers.

Anchors like `#s_abbamammamia` are used as URL fragments on the live
site, so they need to stay stable across rerenders. The rule matches
the legacy C# `SongTitleToLink`: lowercase the source string and
strip every non-word character (where "word" is `[A-Za-z0-9_]`), then
prepend `s_`.

Document this here because the IDs are observable from outside this
repo — people bookmark and link to specific songs.
"""

from __future__ import annotations

import re

_NON_WORD_RE = re.compile(r"[^\w]", flags=re.ASCII)


def song_id(artist: str, title: str) -> str:
    """Return the stable HTML id (e.g. `s_abbamammamia`) for a song."""
    return "s_" + _NON_WORD_RE.sub("", f"{artist} - {title}".lower())
