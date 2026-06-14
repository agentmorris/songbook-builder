"""Selector + config unit tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from songbook_builder.config import (
    ArtistSelector,
    ListSelector,
    RegexSelector,
    TagSelector,
    YearRangeSelector,
    ConfigError,
    load_config,
)
from songbook_builder.model import Section, Song
from songbook_builder.selector import (
    SelectorError,
    _clean_artist,
    select_for_songbook,
)


def _song(
    filename: str,
    *,
    artist: str = "",
    title: str = "",
    year: int | None = None,
    tags: dict[str, list[str]] | None = None,
) -> Song:
    s = Song(
        path=Path(filename),
        filename=filename,
        artist_from_filename=artist,
        title_from_filename=title,
        artist=artist,
        title=title,
        year=year,
        tags=dict(tags or {}),
    )
    # `select_for_songbook` doesn't read sections; leave default.
    s.sections.append(Section(kind="body"))
    return s


# --- _clean_artist -------------------------------------------------------


def test_clean_artist_normalizes_whitespace_and_punctuation():
    assert _clean_artist("Billy Joel") == "billyjoel"
    assert _clean_artist("BILLY JOEL") == "billyjoel"
    assert _clean_artist("Crosby, Stills & Nash") == "crosbystillsnash"


# --- artist selector -----------------------------------------------------


def _book(name: str, selector):
    """Build a SongbookConfig with defaults for everything else."""
    from songbook_builder.config import PdfConfig, SongbookConfig, SubtitleConfig
    return SongbookConfig(
        name=name, title=name, selector=selector,
        subtitle=SubtitleConfig(), pdf=PdfConfig(enabled=False),
    )


def test_artist_selector_matches_with_normalization():
    songs = [
        _song("Billy Joel - Piano Man.txt", artist="Billy Joel", title="Billy Joel - Piano Man"),
        _song("Abba - Mamma Mia.txt", artist="Abba", title="Abba - Mamma Mia"),
        _song("Billy Joel - Vienna.txt", artist="Billy Joel", title="Billy Joel - Vienna"),
    ]
    book = _book("billy_joel", ArtistSelector(value="Billy Joel"))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == [
        "Billy Joel - Piano Man",
        "Billy Joel - Vienna",
    ]


def test_artist_selector_cover_pass_appends_with_cover_subtitle():
    songs = [
        _song("Billy Joel - Piano Man.txt", artist="Billy Joel", title="Billy Joel - Piano Man"),
        _song(
            "Garth Brooks - Shameless.txt",
            artist="Garth Brooks", title="Garth Brooks - Shameless",
            tags={"cover_artist": ["Billy Joel:1989"]},
        ),
    ]
    book = _book("billy_joel", ArtistSelector(value="Billy Joel"))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == [
        "Billy Joel - Piano Man",
        "Garth Brooks - Shameless",
    ]
    # Primary match has no subtitle; cover-pass song has "cover".
    assert out[0].subtitle == ""
    assert out[1].subtitle == "cover"


# --- year_range selector -------------------------------------------------


def test_year_range_selector_includes_bounds():
    songs = [
        _song("a.txt", title="a", year=1965),
        _song("b.txt", title="b", year=1970),
        _song("c.txt", title="c", year=1975),
        _song("d.txt", title="d", year=1976),
        _song("e.txt", title="e", year=None),
    ]
    book = _book("mid", YearRangeSelector(start=1966, end=1975))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == ["b", "c"]


def test_year_range_cover_pass_matches_cover_year():
    songs = [
        _song("a.txt", title="a", year=1970),
        _song(
            "later_cover.txt", title="later_cover", year=2010,
            tags={"cover_artist": ["Original:1972"]},
        ),
    ]
    book = _book("mid", YearRangeSelector(start=1966, end=1975))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == ["a", "later_cover"]
    assert out[1].subtitle == "cover"


# --- tag selector --------------------------------------------------------


def test_tag_selector_matches_presence_not_value():
    songs = [
        _song("a.txt", title="a", tags={"soundtrack": ["Top Gun"]}),
        _song("b.txt", title="b", tags={"soundtrack": [""]}),
        _song("c.txt", title="c"),
    ]
    book = _book("soundtracks", TagSelector(value="soundtrack"))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == ["a", "b"]


def test_tag_subtitle_fills_from_named_tag():
    from songbook_builder.config import PdfConfig, SongbookConfig, SubtitleConfig
    songs = [_song("a.txt", title="a", tags={"soundtrack": ["Top Gun"]})]
    book = SongbookConfig(
        name="soundtracks", title="soundtracks",
        selector=TagSelector(value="soundtrack"),
        subtitle=SubtitleConfig(tag="soundtrack"),
        pdf=PdfConfig(enabled=False),
    )
    out = select_for_songbook(songs, book)
    assert out[0].subtitle == "Top Gun"


def test_subtitle_falls_back_when_primary_missing():
    from songbook_builder.config import PdfConfig, SongbookConfig, SubtitleConfig
    songs = [_song("a.txt", title="a", year=1972, tags={"year": ["1972"]})]
    book = SongbookConfig(
        name="mid", title="mid",
        selector=YearRangeSelector(start=1966, end=1975),
        subtitle=SubtitleConfig(tag="missing", fallback_tag="year"),
        pdf=PdfConfig(enabled=False),
    )
    out = select_for_songbook(songs, book)
    assert out[0].subtitle == "1972"


# --- regex selector ------------------------------------------------------


def test_regex_selector_uses_substring_match():
    songs = [
        _song("Beatles - Yesterday.txt", title="Beatles - Yesterday"),
        _song("Abba - SOS.txt", title="Abba - SOS"),
    ]
    book = _book("beatles_only", RegexSelector(pattern="Beatles"))
    out = select_for_songbook(songs, book)
    assert [s.title for s in out] == ["Beatles - Yesterday"]


def test_dot_regex_matches_everything():
    songs = [
        _song("a.txt", title="a"),
        _song("b.txt", title="b"),
    ]
    book = _book("all", RegexSelector(pattern="."))
    out = select_for_songbook(songs, book)
    assert len(out) == 2


# --- list selector -------------------------------------------------------


def test_list_selector_orders_by_list_file(tmp_path: Path):
    list_path = tmp_path / "setlist.txt"
    list_path.write_text(textwrap.dedent("""
        # comment line, ignored
        Second
        First
    """).strip() + "\n", encoding="utf-8")

    songs = [
        _song("a.txt", title="First"),
        _song("b.txt", title="Second"),
        _song("c.txt", title="Third"),
    ]
    book = _book("setlist", ListSelector(file=list_path))
    out = select_for_songbook(songs, book)
    # Order matches list file, NOT input order.
    assert [s.title for s in out] == ["Second", "First"]


def test_list_selector_missing_title_raises(tmp_path: Path):
    list_path = tmp_path / "setlist.txt"
    list_path.write_text("Nonexistent\n", encoding="utf-8")
    songs = [_song("a.txt", title="First")]
    book = _book("setlist", ListSelector(file=list_path))
    with pytest.raises(SelectorError):
        select_for_songbook(songs, book)


# --- config loader -------------------------------------------------------


def test_load_config_round_trip(tmp_path: Path):
    cfg_path = tmp_path / "songbooks.yaml"
    cfg_path.write_text(textwrap.dedent("""
        songbooks:
          - name: dan_songbook
            title: Dan's Songbook
            selector:
              type: regex
              pattern: '.'
            pdf:
              enabled: true
              toc: true
          - name: billy_joel
            title: Billy Joel
            selector:
              type: artist
              value: Billy Joel
    """), encoding="utf-8")
    cfg = load_config(cfg_path)
    assert [b.name for b in cfg.songbooks] == ["dan_songbook", "billy_joel"]
    assert isinstance(cfg.songbooks[0].selector, RegexSelector)
    assert cfg.songbooks[0].pdf.toc is True
    assert isinstance(cfg.songbooks[1].selector, ArtistSelector)


def test_load_config_rejects_unknown_field(tmp_path: Path):
    cfg_path = tmp_path / "songbooks.yaml"
    cfg_path.write_text(textwrap.dedent("""
        songbooks:
          - name: foo
            title: Foo
            selector:
              type: regex
              pattern: '.'
            unknown_field: oops
    """), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg_path)


def test_load_config_rejects_unknown_selector_type(tmp_path: Path):
    cfg_path = tmp_path / "songbooks.yaml"
    cfg_path.write_text(textwrap.dedent("""
        songbooks:
          - name: foo
            title: Foo
            selector:
              type: telepathy
    """), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg_path)


def test_load_config_rejects_duplicate_name(tmp_path: Path):
    cfg_path = tmp_path / "songbooks.yaml"
    cfg_path.write_text(textwrap.dedent("""
        songbooks:
          - name: foo
            title: Foo
            selector: {type: regex, pattern: '.'}
          - name: foo
            title: Foo 2
            selector: {type: regex, pattern: 'x'}
    """), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg_path)
