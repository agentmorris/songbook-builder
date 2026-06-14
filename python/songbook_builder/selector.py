"""Select the songs that belong in a given songbook.

Implements the five source types from the legacy C# tool:

  - `regex`       — filename (basename) matched against a Python regex.
  - `tag`         — song has the named tag (`{name}` or `{name:...}`).
  - `artist`      — song's `{artist}` tag matches after normalization
                    (strip whitespace, commas, ampersands; lowercase).
  - `year_range`  — song's `{year}` tag is in `[start, end]`.
  - `list`        — songs listed in an external `songbooks/*.txt` file,
                    matched by exact `{title}` tag, in list order.

For `artist` and `year_range`, a second cover-pass appends songs whose
`{cover_artist:Artist:Year}` matches the same selector. Those songs
get the literal subtitle "cover".

The selector reads the parsed `Song` model produced by Phase 1; it
does not re-read the source files.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .config import (
    ArtistSelector,
    ListSelector,
    RegexSelector,
    Selector,
    SongbookConfig,
    SubtitleConfig,
    TagSelector,
    YearRangeSelector,
)
from .model import Song


class SelectorError(Exception):
    """Raised when the selector cannot produce a valid songbook —
    e.g. a list-file references titles that aren't in the corpus."""


def select_for_songbook(
    songs: Iterable[Song], book: SongbookConfig, *, root: Path | None = None,
) -> list[Song]:
    """Return the songs that belong in `book`, in render order.

    The returned list contains the same `Song` objects as the input
    iterable (no copies); their `subtitle` attribute is mutated to
    reflect the songbook-specific subtitle. Callers that need to use
    the same `Song` in two songbooks should deep-copy first.

    `root` is the directory `book.selector.file` paths are resolved
    against (for `list` selectors). Defaults to the current working
    directory.
    """
    songs = list(songs)
    selector = book.selector

    if isinstance(selector, ListSelector):
        return _select_list(songs, selector, book.subtitle, root)

    # The four "iterate-all-songs" selectors share the same shape.
    matched: list[Song] = []
    matched_ids: set[int] = set()
    for s in songs:
        if _matches_primary(s, selector):
            matched.append(s)
            matched_ids.add(id(s))
            _apply_subtitle(s, book.subtitle, is_cover=False)

    # Cover-pass for artist and year_range songbooks.
    if isinstance(selector, (ArtistSelector, YearRangeSelector)):
        for s in songs:
            if id(s) in matched_ids:
                continue
            if _matches_cover(s, selector):
                s.subtitle = "cover"
                matched.append(s)
                matched_ids.add(id(s))

    return matched


# --- per-selector matching ----------------------------------------------


def _matches_primary(song: Song, selector: Selector) -> bool:
    if isinstance(selector, RegexSelector):
        # C# `Regex.Match(filename, pattern)` is a substring search,
        # not a full-match. Use `re.search` to mirror that.
        return re.search(selector.pattern, song.filename) is not None

    if isinstance(selector, TagSelector):
        return selector.value in song.tags

    if isinstance(selector, ArtistSelector):
        return _clean_artist(song.artist) == _clean_artist(selector.value)

    if isinstance(selector, YearRangeSelector):
        if song.year is None:
            return False
        return selector.start <= song.year <= selector.end

    raise TypeError(f"unhandled primary selector: {type(selector).__name__}")


def _matches_cover(song: Song, selector: Selector) -> bool:
    """Cover-pass match: song's {cover_artist} entries cite an artist
    or year that matches the selector."""
    raw_entries = song.tags.get("cover_artist", [])
    for entry in raw_entries:
        parsed = _parse_cover_artist(entry)
        if parsed is None:
            continue
        cover_artist, cover_year = parsed
        if isinstance(selector, ArtistSelector):
            if _clean_artist(cover_artist) == _clean_artist(selector.value):
                return True
        elif isinstance(selector, YearRangeSelector):
            if selector.start <= cover_year <= selector.end:
                return True
    return False


def _parse_cover_artist(entry: str) -> tuple[str, int] | None:
    """Parse a `cover_artist` tag value of the form `Artist:Year`."""
    parts = entry.split(":")
    if len(parts) != 2:
        return None
    artist = parts[0].strip()
    try:
        year = int(parts[1].strip())
    except ValueError:
        return None
    return artist, year


# --- list selector -------------------------------------------------------


def _select_list(
    songs: list[Song],
    selector: ListSelector,
    subtitle: SubtitleConfig,
    root: Path | None,
) -> list[Song]:
    list_path = selector.file
    if not list_path.is_absolute() and root is not None:
        list_path = root / list_path

    if not list_path.is_file():
        raise SelectorError(f"list file not found: {list_path}")

    titles = _read_list_file(list_path)
    if not titles:
        raise SelectorError(f"list file has no titles: {list_path}")

    # Index songs by their {title} tag value (exact match, mirroring
    # the C# behavior). A song with no {title} tag won't be indexed.
    by_title: dict[str, Song] = {}
    for s in songs:
        if s.title and s.title not in by_title:
            by_title[s.title] = s

    out: list[Song] = []
    missing: list[str] = []
    for title in titles:
        match = by_title.get(title)
        if match is None:
            missing.append(title)
            continue
        _apply_subtitle(match, subtitle, is_cover=False)
        out.append(match)

    if missing:
        raise SelectorError(
            f"list file {list_path} references {len(missing)} title(s) "
            f"not found in the corpus: " + ", ".join(repr(t) for t in missing)
        )

    return out


def _read_list_file(path: Path) -> list[str]:
    """Read a `songbooks/*.txt` set-list file.

    One title per non-blank line; lines beginning with `#` are
    comments. Whitespace around each title is stripped.
    """
    out: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out.append(line)
    return out


# --- helpers ------------------------------------------------------------


def _clean_artist(s: str) -> str:
    """Strip whitespace, commas, and ampersands; lowercase.

    Matches the C# `CleanArtist` normalization so artist matching
    treats "Billy Joel", "billyjoel", and "BILLY JOEL" as equivalent.
    """
    return re.sub(r"\s+", "", s).replace(",", "").replace("&", "").lower()


def _apply_subtitle(song: Song, cfg: SubtitleConfig, *, is_cover: bool) -> None:
    """Set `song.subtitle` based on the songbook's subtitle config.

    For cover-pass songs, callers set the subtitle to "cover" directly
    and don't call this helper. Here we handle the non-cover case.
    """
    if is_cover:
        song.subtitle = "cover"
        return

    primary = cfg.tag
    fallback = cfg.fallback_tag

    if primary:
        value = _first_tag_value(song, primary)
        if value:
            song.subtitle = value
            return
    if fallback:
        value = _first_tag_value(song, fallback)
        if value:
            song.subtitle = value
            return

    # No subtitle requested or no matching tag value; leave blank.
    song.subtitle = ""


def _first_tag_value(song: Song, tag_name: str) -> str:
    values = song.tags.get(tag_name)
    if not values:
        return ""
    return values[0].strip()
