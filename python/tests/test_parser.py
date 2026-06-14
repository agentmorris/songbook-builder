"""Parser unit tests.

These focus on the line-tokenizer (especially the space-after-chord
semantic) and a few headline validation rules. Whole-corpus parsing is
exercised by the `validate` CLI subcommand against the real `songs/`
tree, not by these tests.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from songbook_builder.errors import ValidationError
from songbook_builder.model import Chunk
from songbook_builder.parser import _tokenize_lyric_line, parse_song


def _write_song(tmp_path: Path, name: str, body: str) -> Path:
    p = tmp_path / name
    p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return p


# --- tokenizer ------------------------------------------------------------


def test_tokenize_simple_chord_lyric():
    chunks = _tokenize_lyric_line("[D]hello world")
    assert chunks == [Chunk(chord="D", lyric="hello world")]


def test_tokenize_leading_lyric_then_chord():
    chunks = _tokenize_lyric_line("There's a fire with[A]in my soul")
    assert chunks == [
        Chunk(chord=None, lyric="There's a fire with"),
        Chunk(chord="A", lyric="in my soul"),
    ]


def test_tokenize_preserves_single_leading_space_after_chord():
    # The space after [D] is the layout signal; one space is preserved.
    chunks = _tokenize_lyric_line("[D] You want a lov[Am/D]e")
    assert chunks == [
        Chunk(chord="D", lyric=" You want a lov"),
        Chunk(chord="Am/D", lyric="e"),
    ]
    assert chunks[0].has_leading_space is True
    assert chunks[1].has_leading_space is False


def test_tokenize_no_space_means_chord_above_lyric():
    chunks = _tokenize_lyric_line("[D]You want a lov[Am/D]e")
    assert chunks == [
        Chunk(chord="D", lyric="You want a lov"),
        Chunk(chord="Am/D", lyric="e"),
    ]
    assert chunks[0].has_leading_space is False


def test_tokenize_collapses_internal_doublespace():
    # Two spaces (typo) collapses to one.
    chunks = _tokenize_lyric_line("[D]hello  world")
    assert chunks == [Chunk(chord="D", lyric="hello world")]


def test_tokenize_collapses_multiple_leading_spaces_to_one():
    # Multiple leading spaces (typo) collapses to one preserved space.
    chunks = _tokenize_lyric_line("[D]   hello")
    assert chunks == [Chunk(chord="D", lyric=" hello")]


def test_tokenize_trims_trailing_whitespace_on_last_chunk():
    chunks = _tokenize_lyric_line("[D]hello   ")
    assert chunks == [Chunk(chord="D", lyric="hello")]


def test_tokenize_chord_only_line():
    chunks = _tokenize_lyric_line("[D] [Daug] [D] [Daug]")
    # Last chunk's trailing whitespace stripped.
    assert chunks == [
        Chunk(chord="D", lyric=" "),
        Chunk(chord="Daug", lyric=" "),
        Chunk(chord="D", lyric=" "),
        Chunk(chord="Daug", lyric=""),
    ]


def test_tokenize_lyric_only_line():
    chunks = _tokenize_lyric_line("There's a fire within my soul")
    assert chunks == [Chunk(chord=None, lyric="There's a fire within my soul")]


# --- end-to-end ----------------------------------------------------------


def _valid_song_body() -> str:
    return """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {year:2020}

        {soc}
        [C]Once upon a time
        {eoc}

        [C]Once upon a time
    """


def test_valid_song_parses_cleanly(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", _valid_song_body())
    song = parse_song(p, strict=True)
    assert song.artist_from_filename == "Foo"
    assert song.title_from_filename == "Bar"
    assert song.key == "C"
    assert song.preferred_key == "C"
    assert song.year == 2020
    assert song.has_chorus is True


def test_leading_blank_lines_are_dropped(tmp_path: Path):
    # The blank line between the header tags and the first comment is
    # spurious and must not survive as a stanza break at the song's
    # start. Blank lines between later content are preserved.
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}

        {c:First comment}

        {c:Second comment}
        {soc}
        [C]Hello
        {eoc}
    """)
    song = parse_song(p, strict=True)
    first_section = song.sections[0]
    # No leading blank — the first line is the first comment.
    assert first_section.lines[0].kind == "comment"
    assert first_section.lines[0].text == "First comment"
    # The blank line the author put *between* the two comments survives.
    kinds = [ln.kind for ln in first_section.lines]
    assert "blank" in kinds


def test_missing_chorus_fails_strict(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}

        [C]Once upon a time
    """)
    with pytest.raises(ValidationError) as ei:
        parse_song(p, strict=True)
    assert any(i.code == "no_chorus" for i in ei.value.issues)


def test_no_chorus_tag_satisfies_chorus_check(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {no_chorus}

        [C]Once upon a time
    """)
    song = parse_song(p, strict=True)
    assert song.has_no_chorus_tag is True


def test_lower_case_chord_flagged(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {soc}
        [c]hello world
        {eoc}
    """)
    with pytest.raises(ValidationError) as ei:
        parse_song(p, strict=True)
    assert any(i.code == "lower_chord" for i in ei.value.issues)


def test_filename_artist_title_mismatch(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Other - Title}
        {artist:Other}
        {key:C}
        {preferred_key:C}
        {soc}
        [C]Hello
        {eoc}
    """)
    with pytest.raises(ValidationError) as ei:
        parse_song(p, strict=True)
    codes = {i.code for i in ei.value.issues}
    assert "title_mismatch" in codes
    assert "artist_mismatch" in codes


def test_xN_repeat_mark_not_flagged_as_lowercase(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {soc}
        [C]Hello
        {eoc}
        x4
    """)
    # Should NOT raise leading_lowercase for `x4`.
    parse_song(p, strict=True)


def test_digit_leading_lyric_not_flagged(tmp_path: Path):
    p = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {soc}
        [C]9 to 5
        {eoc}
    """)
    parse_song(p, strict=True)
