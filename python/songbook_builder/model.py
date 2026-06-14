"""In-memory data model for a parsed song.

The parser produces a tree of these objects from a chordpro `.txt` file.
The renderers (HTML and PDF) consume the tree directly without re-parsing.

Design notes:

* A `Chunk` is the smallest unit a renderer sees: an optional chord paired
  with the lyric fragment that immediately follows it on the same source
  line. The first chunk on a line may have `chord=None` when the line
  starts with lyric text.

* A `Chunk.lyric` is the result of collapsing all whitespace runs to a
  single space, with one important exception: a *single* leading space
  on the lyric is preserved as a meaningful layout signal. It tells the
  renderer the chord sits to the left of the next word rather than
  directly above it. See `parser.py` for the tokenization rules.

* Blank lines in the source become `Line(kind='blank')` so stanza breaks
  survive round-tripping into the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Chunk:
    """A chord (optional) followed by a contiguous run of lyric text."""

    chord: Optional[str]
    lyric: str

    @property
    def has_leading_space(self) -> bool:
        """True when this chunk's lyric starts with a single significant
        space — i.e. the chord should be rendered offset to the left of
        the following word, not directly above it."""
        return self.lyric.startswith(" ")


@dataclass
class Line:
    """One source line of a song body, classified by kind.

    Kinds:
      - 'lyric':       chord+lyric chunks, possibly with a leading
                       chord-only or lyric-only chunk
      - 'chord_only':  line that has chord brackets but no actual lyric
                       text (e.g. `[D] [Daug] [D] [Daug]`)
      - 'comment':     `{c:...}` inline comment; `text` holds the body
      - 'tab':         a raw line inside a `{sot}`/`{eot}` block; `text`
                       holds the line verbatim
      - 'blank':       blank source line (stanza break)
    """

    kind: str
    chunks: list[Chunk] = field(default_factory=list)
    text: str = ""


@dataclass
class Section:
    """A grouped run of `Line`s.

    Kinds:
      - 'body':   default content between (and around) chorus/tab blocks
      - 'chorus': `{soc}` ... `{eoc}` block — renderer marks with left bar
      - 'tab':    `{sot}` ... `{eot}` block — renderer uses monospace
    """

    kind: str
    lines: list[Line] = field(default_factory=list)


@dataclass
class Song:
    """One parsed song.

    `tags` carries every `{name:value}` tag the parser saw, keyed by
    field name (e.g. `tags['cover_artist']` is a list of `Artist:Year`
    strings). The well-known fields (`key`, `preferred_key`, `year`,
    `title`, `artist`) are also surfaced as attributes for convenience.

    `subtitle` is filled in by the selector at songbook-build time
    (e.g. `(1972)` or `cover`); the parser leaves it blank.
    """

    path: Path
    filename: str
    artist_from_filename: str
    title_from_filename: str
    tags: dict[str, list[str]] = field(default_factory=dict)
    title: str = ""
    artist: str = ""
    key: str = ""
    preferred_key: str = ""
    year: Optional[int] = None
    has_chorus: bool = False
    has_no_chorus_tag: bool = False
    sections: list[Section] = field(default_factory=list)
    subtitle: str = ""

    def get_tag(self, name: str, default: str = "") -> str:
        """First value of a tag, or `default` if absent or empty-valued."""
        values = self.tags.get(name)
        if not values:
            return default
        return values[0]
