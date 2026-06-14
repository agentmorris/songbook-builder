"""Transposer unit tests.

Cover chord-by-chord rewriting across the sharp/flat preference
decision, including:

  - common transpositions across many semitone offsets
  - slash chords (`C/G`, `Am/D`, etc.)
  - chord-quality suffix preservation (`maj7`, `sus4`, `add9`, ...)
  - whole-song transposition that mutates the parsed model in place
  - error cases (mismatched major/minor)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from songbook_builder.model import Chunk, Line, Section, Song
from songbook_builder.transpose import (
    TranspositionError,
    transpose_chord,
    transpose_song,
)


# --- transpose_chord -----------------------------------------------------


def _t(chord: str, offset: int, sharp: bool) -> str:
    return transpose_chord(chord, offset=offset, prefer_sharp=sharp)


def test_offset_zero_is_passthrough():
    assert _t("Am7", 0, True) == "Am7"


def test_simple_root_shifts_with_sharp_preference():
    # G major up to A major: +2 semitones, sharp preference.
    assert _t("G", 2, True) == "A"
    assert _t("C", 2, True) == "D"
    assert _t("F", 2, True) == "G"
    # F# is at pitch 6, +2 = 8 = G# (sharp) or Ab (flat).
    assert _t("F#", 2, True) == "G#"


def test_simple_root_shifts_with_flat_preference():
    # C major down to Bb (i.e. +10 semitones).
    assert _t("C", 10, False) == "Bb"
    assert _t("F", 10, False) == "Eb"
    # G chord +10 semitones = pitch 5 = F.
    assert _t("G", 10, False) == "F"


def test_minor_quality_suffix_preserved():
    assert _t("Am", 3, True) == "Cm"
    assert _t("Em7", 5, True) == "Am7"
    assert _t("Cmaj7", 2, True) == "Dmaj7"
    assert _t("Dsus4", 5, True) == "Gsus4"
    assert _t("Eadd9", 2, True) == "F#add9"


def test_slash_chord_transposes_both_root_and_bass():
    # D/F# transposed +2 semitones = E/G#.
    assert _t("D/F#", 2, True) == "E/G#"
    # Am/D transposed +3 semitones = Cm/F.
    assert _t("Am/D", 3, True) == "Cm/F"


def test_slash_chord_with_flat_preference():
    # G/D up by 1 semitone, with flat preference = Ab/Eb.
    assert _t("G/D", 1, False) == "Ab/Eb"


def test_input_can_be_either_sharp_or_flat_spelling():
    # Db and C# are enharmonic — same chromatic pitch (1).
    assert _t("Db", 0, True) == "Db"          # passthrough with offset 0
    assert _t("Db", 1, True) == "D"           # pitch 1 + 1 = pitch 2 = D
    # Going from F major up to G major: +2 semitones, sharp pref.
    # Bb (pitch 10) → C (pitch 0).
    assert _t("Bb", 2, True) == "C"


def test_unrecognized_chord_token_is_passthrough():
    assert _t("NC", 3, True) == "NC"
    assert _t("???", 3, True) == "???"


# --- key/pref combinations -----------------------------------------------


@pytest.mark.parametrize("source,target,prefer_sharp,chord,expected", [
    # Common transpositions from the legacy songbook.
    ("D", "A", True, "D", "A"),
    ("D", "A", True, "G", "D"),
    ("D", "A", True, "Bm", "F#m"),
    ("D", "A", True, "Am/D", "Em/A"),
    # E to G (+3 semitones), sharp pref.
    ("E", "G", True, "E", "G"),
    ("E", "G", True, "A", "C"),
    ("E", "G", True, "B7", "D7"),
    # C to F (+5 semitones), flat pref (F is in flatKeys, not sharpKeys).
    ("C", "F", False, "C", "F"),
    ("C", "F", False, "G", "C"),
    ("C", "F", False, "Am", "Dm"),
    ("C", "F", False, "F", "Bb"),
])
def test_table_driven_transpositions(source, target, prefer_sharp, chord, expected):
    # Compute the actual offset rather than hard-coding it so the test
    # is honest about the input pair.
    from songbook_builder.transpose import NOTE_TO_PITCH
    offset = (NOTE_TO_PITCH[target] - NOTE_TO_PITCH[source]) % 12
    assert _t(chord, offset, prefer_sharp) == expected


# --- transpose_song ------------------------------------------------------


def _make_song(key: str, preferred: str, chords: list[str]) -> Song:
    chunks = [Chunk(chord=c, lyric=" word") for c in chords]
    line = Line(kind="lyric", chunks=chunks)
    section = Section(kind="body", lines=[line])
    return Song(
        path=Path("dummy.txt"),
        filename="dummy.txt",
        artist_from_filename="X",
        title_from_filename="Y",
        key=key,
        preferred_key=preferred,
        sections=[section],
    )


def test_transpose_song_rewrites_all_chords():
    # D → A: +7 semitones, sharp preference.
    song = _make_song("D", "A", ["D", "G", "Bm", "A"])
    transpose_song(song)
    chunks = song.sections[0].lines[0].chunks
    assert [c.chord for c in chunks] == ["A", "D", "F#m", "E"]
    assert song.key == "A"


def test_transpose_song_no_op_when_keys_match():
    song = _make_song("G", "G", ["G", "C", "D", "Em"])
    transpose_song(song)
    chunks = song.sections[0].lines[0].chunks
    assert [c.chord for c in chunks] == ["G", "C", "D", "Em"]
    assert song.key == "G"


def test_transpose_song_preserves_lyric_and_kind():
    song = _make_song("C", "F", ["C"])
    line = song.sections[0].lines[0]
    line.chunks[0].lyric = " hello"
    transpose_song(song)
    assert line.kind == "lyric"
    assert line.chunks[0].lyric == " hello"
    assert line.chunks[0].chord == "F"


def test_transpose_song_minor_to_major_raises():
    song = _make_song("Am", "C", ["Am"])
    with pytest.raises(TranspositionError):
        transpose_song(song)


def test_transpose_song_minor_to_minor_works():
    # Em → Am: +5 semitones. Target Am uses sharp spelling (A is a
    # sharp key root). Em(4)+5=9=Am; G(7)+5=0=C; D(2)+5=7=G; C(0)+5=5=F.
    song = _make_song("Em", "Am", ["Em", "G", "D", "C"])
    transpose_song(song)
    chunks = song.sections[0].lines[0].chunks
    assert [c.chord for c in chunks] == ["Am", "C", "G", "F"]
    assert song.key == "Am"
