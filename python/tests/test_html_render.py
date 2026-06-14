"""HTML renderer + supporting helpers."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from songbook_builder.config import (
    PdfConfig,
    RegexSelector,
    SongbookConfig,
    SubtitleConfig,
)
from songbook_builder.html_render import HtmlRenderer
from songbook_builder.ids import song_id
from songbook_builder.parser import parse_song
from songbook_builder.text_shape import shape_text


# --- ids -----------------------------------------------------------------


def test_song_id_matches_legacy_rule():
    # Strip every non-word character (non-[A-Za-z0-9_]) and lowercase.
    assert song_id("Abba", "Mamma Mia") == "s_abbamammamia"
    assert song_id("A-Ha", "Take On Me") == "s_ahatakeonme"
    assert song_id("Foo", "Bar?") == "s_foobar"


# --- text shape ----------------------------------------------------------


def test_shape_arrow():
    assert shape_text("Cool --> story") == "Cool → story"


def test_shape_single_quotes_left_after_space():
    # "'hello world'" — opening quote at start, closing quote at end.
    assert shape_text("'hello'") == "‘hello’"
    # Quote inside a word is a right quote (apostrophe).
    assert shape_text("don't") == "don’t"
    # Quote after space is a left quote.
    assert shape_text("say 'hi'") == "say ‘hi’"


def test_shape_double_quotes_alternate():
    assert shape_text('"hello"') == "“hello”"
    assert shape_text('"a" "b"') == "“a” “b”"


# --- renderer end-to-end ------------------------------------------------


def _book(split: bool = False) -> SongbookConfig:
    return SongbookConfig(
        name="tiny",
        title="Tiny Songbook",
        selector=RegexSelector(pattern="."),
        subtitle=SubtitleConfig(),
        split=split,
        html=True,
        pdf=PdfConfig(enabled=False),
    )


def _write_song(tmp_path: Path, name: str, body: str) -> Path:
    p = tmp_path / name
    p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return p


def test_render_full_contains_song_anchor_and_data_key(tmp_path: Path):
    song_path = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {c:Originally in C, I play in C}
        {soc}
        [C]Hello world
        {eoc}
        [F]Verse [G]line
    """)
    song = parse_song(song_path, strict=True)
    html = HtmlRenderer(_book(), [song]).render_full()

    # Stable ID.
    assert 's_foobar"' in html or "id=\"s_foobar\"" in html
    # data-key reflects the (already-transposed) song key.
    assert 'data-key="C"' in html
    # Chord and lyric are present.
    assert '<span class="ch">C</span>' in html
    assert 'Hello world' in html
    # Chorus block wraps the lyric line.
    assert '<section class="chorus">' in html
    # Comment surfaced as song-level subtitle line.
    assert "Originally in C, I play in C" in html


def test_render_split_song_writes_one_song_no_toc(tmp_path: Path):
    song_path = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {soc}
        [C]Hello
        {eoc}
    """)
    song = parse_song(song_path, strict=True)
    book = _book(split=True)
    out_dir = tmp_path / "out"

    HtmlRenderer(book, [song]).write(out_dir)

    # Full file at top level.
    assert (out_dir / "tiny.html").is_file()
    # Split dir + index + per-song file.
    assert (out_dir / "tiny_split" / "index.html").is_file()
    assert (out_dir / "tiny_split" / "s_foobar.html").is_file()

    # Split index has the TOC but no song bodies.
    idx = (out_dir / "tiny_split" / "index.html").read_text(encoding="utf-8")
    assert '<section class="toc">' in idx
    assert '<section class="song"' not in idx

    # Per-song page has the body but no TOC.
    song_html = (out_dir / "tiny_split" / "s_foobar.html").read_text(encoding="utf-8")
    assert '<section class="song"' in song_html
    assert '<section class="toc">' not in song_html
    # JS songLinks array is emitted only on split pages.
    assert 'songLinks' in song_html


def test_chord_only_line_gets_chord_only_class(tmp_path: Path):
    song_path = _write_song(tmp_path, "Foo - Bar.txt", """
        {title:Foo - Bar}
        {artist:Foo}
        {key:C}
        {preferred_key:C}
        {soc}
        [C] [D] [G] [C]
        Hello world
        {eoc}
    """)
    song = parse_song(song_path, strict=True)
    html = HtmlRenderer(_book(), [song]).render_full()
    assert 'class="lyric-line chord-only"' in html
