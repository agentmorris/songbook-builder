"""Parse a chordpro `.txt` song file into a `Song`.

The parser is a single forward pass over the file. It surfaces strict
validation issues as `ValidationIssue` records; the caller decides
whether to raise (strict mode) or log (skip-validation mode).

Match the C# `SongbookPreparer.ProcessFile` behavior for which conditions
are flagged, but model the result as structured `Section`/`Line`/`Chunk`
data rather than a flat tag dictionary plus rendered HTML.
"""

from __future__ import annotations

import re
from pathlib import Path

from .errors import ValidationError, ValidationIssue
from .model import Chunk, Line, Section, Song


# Tag names that may appear as `{name:value}` KVPs.
_KVP_TAGS: frozenset[str] = frozenset({
    "artist",
    "transcription_version",
    "online_version",
    "title",
    "key",
    "preferred_key",
    "c",
    "define",
    "arrangement",
    "note",
    "year",
    "cover_artist",
    "soundtrack",
    "x",
})

# Tag names that may appear as bare `{name}` flags.
_BARE_TAGS: frozenset[str] = frozenset({
    "c", "sot", "eot", "soc", "eoc", "no_chorus", "x",
})

# Recognizes `[chord-token]` inside a body line. Matches non-greedily on
# the inner text so adjacent brackets don't merge.
_CHORD_SPLIT_RE = re.compile(r"(\[[^\]]*\])")

# Whole-line tag match: a `{...}` that takes up the entire line (after
# trimming whitespace). Lines may also be of the form `{c:Intro}` only —
# we don't currently support tags embedded mid-line.
_TAG_RE = re.compile(r"^\{(.*)\}$")

# KVP shape inside a tag body: `name : value` (value may contain colons).
_KVP_RE = re.compile(r"^([^:]+):(.*)$")

# A chord that starts with a lower-case letter, e.g. `[am]`, `[a/G]`,
# `[D/g]`. We use this to flag songs with lower-case chord typos.
_LOWER_CHORD_RE = re.compile(r"\[[a-z]|/[a-z]\]")


def parse_song(path: Path, strict: bool = True) -> Song:
    """Parse a single `.txt` file into a `Song`.

    When `strict` is True, raises `ValidationError` if the file fails any
    validation check. When False, validation issues are silently dropped
    (the caller has opted out of strict checks for local iteration).
    """
    issues: list[ValidationIssue] = []
    song = _parse_song_impl(path, issues)
    if strict and issues:
        raise ValidationError(issues)
    return song


def parse_song_collecting(path: Path) -> tuple[Song, list[ValidationIssue]]:
    """Parse a song and return both the song and any validation issues
    without raising. Useful for the `validate` CLI subcommand which wants
    to report every issue across the whole corpus."""
    issues: list[ValidationIssue] = []
    song = _parse_song_impl(path, issues)
    return song, issues


def _parse_song_impl(path: Path, issues: list[ValidationIssue]) -> Song:
    text = _read_song_text(path)
    raw_lines = text.splitlines()

    # Filename → artist + title. Match the C# split-on-" - " rule.
    stem = path.stem
    name_parts = stem.split(" - ", 1)
    if len(name_parts) != 2:
        issues.append(ValidationIssue(
            path=path, code="filename",
            message=f"filename must be 'Artist - Title.txt', got '{path.name}'",
        ))
        artist_from_filename = ""
        title_from_filename = stem
    else:
        artist_from_filename = name_parts[0].strip()
        title_from_filename = name_parts[1].strip()

    song = Song(
        path=path,
        filename=path.name,
        artist_from_filename=artist_from_filename,
        title_from_filename=title_from_filename,
    )

    # Pre-scan: any lower-case chord anywhere in the file?
    if _LOWER_CHORD_RE.search(text):
        m = _LOWER_CHORD_RE.search(text)
        # Find which line it lives on for a better error message.
        offset = m.start() if m else 0
        line_no = text.count("\n", 0, offset) + 1
        issues.append(ValidationIssue(
            path=path, code="lower_chord", line_no=line_no,
            message=f"lower-case chord token '{m.group(0) if m else ''}'",
            line_text=raw_lines[line_no - 1] if line_no <= len(raw_lines) else None,
        ))

    # Section assembly state.
    current = Section(kind="body")
    song.sections.append(current)

    def start_section(kind: str) -> None:
        nonlocal current
        current = Section(kind=kind)
        song.sections.append(current)

    in_chorus = False
    in_tab = False
    found_chorus = False
    found_no_chorus_tag = False
    found_title = False
    found_artist = False
    found_key = False

    for idx, raw_line in enumerate(raw_lines, start=1):
        # Preserve the visual line including indentation for tab lines,
        # but classify based on the stripped form.
        stripped = raw_line.strip()

        # Blank line → stanza break in the current section.
        if stripped == "":
            current.lines.append(Line(kind="blank"))
            continue

        # Inside a tab block, every non-tag line is preserved verbatim.
        if in_tab and not (stripped.startswith("{") and stripped.endswith("}")):
            current.lines.append(Line(kind="tab", text=raw_line))
            continue

        # Tag line vs body line.
        if "{" in stripped or "}" in stripped:
            if "{" in stripped and "}" not in stripped:
                issues.append(ValidationIssue(
                    path=path, code="missing_close_bracket", line_no=idx,
                    message="open brace with no matching close brace",
                    line_text=raw_line,
                ))
                continue
            if "}" in stripped and "{" not in stripped:
                issues.append(ValidationIssue(
                    path=path, code="mismatched_end_token", line_no=idx,
                    message="close brace with no matching open brace",
                    line_text=raw_line,
                ))
                continue

            m = _TAG_RE.match(stripped)
            if not m:
                # Malformed tag (e.g. text before/after the braces); fall
                # through and warn.
                issues.append(ValidationIssue(
                    path=path, code="invalid_token", line_no=idx,
                    message="malformed tag (not a whole-line `{...}`)",
                    line_text=raw_line,
                ))
                continue

            tag_body = m.group(1)
            kvp = _KVP_RE.match(tag_body)
            if kvp:
                field_name = kvp.group(1).strip()
                field_value = kvp.group(2).strip()
                if field_name not in _KVP_TAGS:
                    issues.append(ValidationIssue(
                        path=path, code="invalid_token", line_no=idx,
                        message=f"unknown KVP tag '{field_name}'",
                        line_text=raw_line,
                    ))

                if field_name == "title":
                    if found_title:
                        issues.append(ValidationIssue(
                            path=path, code="multiple_title", line_no=idx,
                            message="multiple {title:...} tags",
                            line_text=raw_line,
                        ))
                    found_title = True
                    song.title = field_value
                    clean_title = field_value.replace("?", "")
                    expected = f"{artist_from_filename} - {title_from_filename}"
                    if clean_title != expected:
                        issues.append(ValidationIssue(
                            path=path, code="title_mismatch", line_no=idx,
                            message=(
                                f"title '{clean_title}' does not match "
                                f"filename-derived '{expected}'"
                            ),
                            line_text=raw_line,
                        ))
                elif field_name == "artist":
                    if found_artist:
                        issues.append(ValidationIssue(
                            path=path, code="multiple_artist", line_no=idx,
                            message="multiple {artist:...} tags",
                            line_text=raw_line,
                        ))
                    found_artist = True
                    song.artist = field_value
                    if field_value != artist_from_filename:
                        issues.append(ValidationIssue(
                            path=path, code="artist_mismatch", line_no=idx,
                            message=(
                                f"artist '{field_value}' does not match "
                                f"filename-derived '{artist_from_filename}'"
                            ),
                            line_text=raw_line,
                        ))
                elif field_name == "key":
                    if found_key:
                        issues.append(ValidationIssue(
                            path=path, code="multiple_key", line_no=idx,
                            message="multiple {key:...} tags",
                            line_text=raw_line,
                        ))
                    found_key = True
                    song.key = field_value
                elif field_name == "preferred_key":
                    song.preferred_key = field_value
                elif field_name == "year":
                    try:
                        song.year = int(field_value)
                    except ValueError:
                        issues.append(ValidationIssue(
                            path=path, code="invalid_year", line_no=idx,
                            message=f"year '{field_value}' is not an integer",
                            line_text=raw_line,
                        ))
                elif field_name == "cover_artist":
                    # Expected shape: "Artist:Year".
                    parts = field_value.split(":")
                    if len(parts) != 2 or not parts[1].strip().isdigit():
                        issues.append(ValidationIssue(
                            path=path, code="illegal_cover_artist", line_no=idx,
                            message=f"cover_artist must be 'Artist:Year', got '{field_value}'",
                            line_text=raw_line,
                        ))

                song.tags.setdefault(field_name, []).append(field_value)

                # KVP comments produce a body Line too.
                if field_name == "c":
                    current.lines.append(Line(kind="comment", text=field_value))

            else:
                # Bare tag, e.g. {soc}.
                bare = tag_body.strip()
                if bare not in _BARE_TAGS:
                    issues.append(ValidationIssue(
                        path=path, code="invalid_token", line_no=idx,
                        message=f"unknown bare tag '{bare}'",
                        line_text=raw_line,
                    ))

                song.tags.setdefault(bare, []).append("")

                if bare == "no_chorus":
                    found_no_chorus_tag = True
                elif bare == "soc":
                    if in_chorus:
                        issues.append(ValidationIssue(
                            path=path, code="nested_chorus", line_no=idx,
                            message="nested {soc} (already inside a chorus)",
                            line_text=raw_line,
                        ))
                    in_chorus = True
                    found_chorus = True
                    start_section("chorus")
                elif bare == "eoc":
                    if not in_chorus:
                        issues.append(ValidationIssue(
                            path=path, code="mismatched_chorus", line_no=idx,
                            message="{eoc} without a preceding {soc}",
                            line_text=raw_line,
                        ))
                    in_chorus = False
                    start_section("body")
                elif bare == "sot":
                    if in_tab:
                        issues.append(ValidationIssue(
                            path=path, code="nested_tab", line_no=idx,
                            message="nested {sot} (already inside a tab block)",
                            line_text=raw_line,
                        ))
                    in_tab = True
                    start_section("tab")
                elif bare == "eot":
                    if not in_tab:
                        issues.append(ValidationIssue(
                            path=path, code="mismatched_tab", line_no=idx,
                            message="{eot} without a preceding {sot}",
                            line_text=raw_line,
                        ))
                    in_tab = False
                    start_section("body")
                # {c} bare with no value is ignored, {x} ditto.

            continue

        # Body line (no braces). Validate bracket balance, classify, tokenize.
        open_brackets = stripped.count("[")
        close_brackets = stripped.count("]")
        if open_brackets != close_brackets:
            issues.append(ValidationIssue(
                path=path, code="incomplete_chord", line_no=idx,
                message=(
                    f"chord brackets unbalanced (`[`={open_brackets}, "
                    f"`]`={close_brackets})"
                ),
                line_text=raw_line,
            ))

        chunks = _tokenize_lyric_line(stripped)
        kind = _classify_body_line(chunks)

        _validate_lyric_text(
            stripped=stripped, chunks=chunks, line_no=idx,
            raw_line=raw_line, path=path, issues=issues, kind=kind,
        )

        current.lines.append(Line(kind=kind, chunks=chunks))

    # End-of-file checks.
    if not found_chorus and not found_no_chorus_tag:
        issues.append(ValidationIssue(
            path=path, code="no_chorus",
            message="song has no {soc}/{eoc} block and no {no_chorus} tag",
        ))
    if in_chorus:
        issues.append(ValidationIssue(
            path=path, code="hanging_chorus",
            message="reached end of file while still inside a chorus",
        ))
    if in_tab:
        issues.append(ValidationIssue(
            path=path, code="hanging_tab",
            message="reached end of file while still inside a tab block",
        ))
    if not found_key:
        issues.append(ValidationIssue(
            path=path, code="missing_key",
            message="song has no {key:...} tag",
        ))
    if not song.preferred_key:
        issues.append(ValidationIssue(
            path=path, code="missing_preferred_key",
            message="song has no {preferred_key:...} tag",
        ))

    song.has_chorus = found_chorus
    song.has_no_chorus_tag = found_no_chorus_tag

    # Drop leading blank lines — blank source lines before the song's
    # first real content (a comment or a chord/lyric line). These are
    # almost always the separator between the header tags and the body,
    # not an intentional stanza break, and stacking them ahead of the
    # first content produces an oversized gap. Only the first section
    # is trimmed, so blank lines that open a later stanza or a chorus
    # are preserved.
    if song.sections:
        first_lines = song.sections[0].lines
        while first_lines and first_lines[0].kind == "blank":
            first_lines.pop(0)

    return song


def _tokenize_lyric_line(line: str) -> list[Chunk]:
    """Split a body line into `Chunk`s.

    Whitespace collapsing rules:
      - Any run of >= 2 whitespace characters within a chunk's lyric
        collapses to a single space (typo handling).
      - The lyric on the *last* chunk of the line has any trailing
        whitespace stripped.
      - A *single* leading space on a chunk's lyric is preserved (it is
        the layout signal that the chord sits to the left of the next
        word rather than directly above it).
    """
    # `_CHORD_SPLIT_RE` keeps the bracket groups as separate items in
    # the resulting list, alternating with the surrounding lyric text.
    parts = _CHORD_SPLIT_RE.split(line)

    chunks: list[Chunk] = []
    # `parts[0]` is the lyric before the first chord (possibly empty).
    leading_lyric = parts[0]
    if leading_lyric != "":
        chunks.append(Chunk(chord=None, lyric=_collapse(leading_lyric)))

    # Subsequent items come in (chord_token, lyric_text) pairs.
    i = 1
    while i < len(parts):
        chord_token = parts[i]
        lyric_text = parts[i + 1] if i + 1 < len(parts) else ""
        # Strip the surrounding brackets from the chord token.
        chord = chord_token[1:-1]
        chunks.append(Chunk(chord=chord, lyric=_collapse(lyric_text)))
        i += 2

    # Strip trailing whitespace from the last chunk's lyric.
    if chunks:
        last = chunks[-1]
        last.lyric = last.lyric.rstrip()

    return chunks


def _collapse(s: str) -> str:
    """Collapse internal whitespace runs to a single space, preserving
    at most one leading space."""
    if s == "":
        return s
    has_leading = s[0].isspace()
    collapsed = re.sub(r"\s+", " ", s.lstrip())
    if has_leading:
        return " " + collapsed
    return collapsed


def _classify_body_line(chunks: list[Chunk]) -> str:
    """Decide whether a body line is 'lyric' or 'chord_only'.

    A line is chord_only when the lyric portion contains no
    alphanumeric characters — i.e. just chord tokens, possibly
    decorated with whitespace and chord-transition arrows like `-->`
    or `->`. Lines like `[E] [A] [B] [C#m] --> [G#m]` are chord
    progressions, not lyrics.
    """
    for c in chunks:
        for ch in c.lyric:
            if ch.isalnum():
                return "lyric"
    return "chord_only"


def _validate_lyric_text(
    *,
    stripped: str,
    chunks: list[Chunk],
    line_no: int,
    raw_line: str,
    path: Path,
    issues: list[ValidationIssue],
    kind: str,
) -> None:
    """Strict-mode checks on the textual portion of a body line.

    Skipped for chord-only lines (the C# parser also skips these).
    """
    if kind == "chord_only":
        return

    # Reconstruct the lyric text without chord brackets.
    lyric_no_chords = "".join(c.lyric for c in chunks).strip()
    if lyric_no_chords == "":
        return

    # First alphanumeric must be upper-case, with carve-outs for 'x4'-style
    # repeat marks and digit-leading lines.
    first_alpha = next(
        (ch for ch in lyric_no_chords if ch.isalpha()),
        None,
    )
    first_char = lyric_no_chords.lstrip()[0] if lyric_no_chords.lstrip() else ""

    if first_alpha is None:
        # No letters in the lyric content. Lines that are entirely
        # digits + punctuation (e.g. the 867-5309 melody-by-digits
        # line) are accepted as legitimate non-textual content. The
        # textual-quality checks below only apply when actual lyrics
        # are present, so just return.
        return
    elif not first_alpha.isupper():
        # Allow 'x' (as in `x4`) and digit-leading lines (e.g. `9 to 5`).
        if first_alpha != "x" and not first_char.isdigit():
            issues.append(ValidationIssue(
                path=path, code="leading_lowercase", line_no=line_no,
                message=f"lyric line starts with lower-case '{first_alpha}'",
                line_text=raw_line,
            ))

    # Last character punctuation check: `.,;:-` are usually wrong at line
    # end. Exceptions: ellipsis `...`, and abbreviations like `O.K.`
    # (i.e. a period two positions before the final period).
    last_char = lyric_no_chords[-1]
    if last_char in ".,;:-":
        acceptable = False
        if lyric_no_chords.endswith("..."):
            acceptable = True
        if (
            len(lyric_no_chords) >= 3
            and lyric_no_chords[-1] == "."
            and lyric_no_chords[-3] == "."
        ):
            acceptable = True
        if not acceptable:
            issues.append(ValidationIssue(
                path=path, code="invalid_last_char", line_no=line_no,
                message=f"lyric line ends with '{last_char}'",
                line_text=raw_line,
            ))


def _read_song_text(path: Path) -> str:
    """Read a song file, tolerating both UTF-8 and Windows-1252.

    The legacy C# pipeline wrote files in the host's default code page
    (Windows-1252 in practice). New files may be written as UTF-8. Try
    UTF-8 first since it surfaces real mojibake; fall back to cp1252
    if that fails.
    """
    raw = path.read_bytes()
    try:
        # utf-8-sig strips a leading UTF-8 BOM if present (common in
        # files saved by Windows editors that defaulted to "UTF-8 with
        # BOM"). Falls back to cp1252 for legacy files written by the
        # C# pipeline on the system code page.
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def parse_directory(
    songs_dir: Path, strict: bool = True
) -> tuple[list[Song], list[ValidationIssue]]:
    """Parse every `.txt` file under `songs_dir`.

    In strict mode, raises `ValidationError` containing every issue
    found across the whole corpus (so the operator sees them all at
    once rather than one at a time). In non-strict mode, returns
    issues alongside the parsed songs.
    """
    songs: list[Song] = []
    all_issues: list[ValidationIssue] = []
    for path in sorted(songs_dir.glob("*.txt")):
        song, issues = parse_song_collecting(path)
        songs.append(song)
        all_issues.extend(issues)
    if strict and all_issues:
        raise ValidationError(all_issues)
    return songs, all_issues
