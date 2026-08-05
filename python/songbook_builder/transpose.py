"""Chord transposition.

Given a `Song` parsed by Phase 1, rewrite every chord in place so the
song renders in its `preferred_key` rather than its source `key`.

Algorithm:

  1. Map source and target keys to chromatic semitone positions.
  2. Compute `offset = (target - source) mod 12` semitones.
  3. For each chord, shift the root (and slash bass, if any) by
     `offset` semitones.
  4. Spell the result using either sharps or flats, depending on
     whether the target key is naturally written with sharps. Keys
     that appear in both tables (C major and a few others) default to
     sharp, matching the legacy C# behavior.

The chord-quality suffix (`m`, `7`, `maj7`, `sus4`, `add9`, `dim`,
`aug`, etc.) is preserved verbatim — we don't interpret it.
"""

from __future__ import annotations

import re

from .model import Song


# --- pitch tables --------------------------------------------------------

# Standard chromatic name tables for output spelling. "E#" and "Cb" /
# "Fb" / "B#" are valid theoretical spellings but the songbook
# convention always writes pitch 5 as "F" and pitch 11 as "B", so the
# output tables use the common forms.
SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES  = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Input parsing — every plausible spelling of every pitch.
NOTE_TO_PITCH: dict[str, int] = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "E#": 5, "F": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

# Keys that the songbook traditionally writes with sharps. Other keys
# (Db, Eb, F, Gb, Ab, Bb) are written with flats. C major can go either
# way; the legacy code defaults to sharp.
SHARP_KEY_ROOTS: frozenset[str] = frozenset({
    "C", "C#", "D", "D#", "E", "F#", "G", "G#", "A", "A#", "B",
})


# A chord token in normalized form: root [quality] [/bass].
_CHORD_RE = re.compile(
    r"^([A-G])(b|#)?([^/]*)(?:/([A-G])(b|#)?(.*))?$",
)


# --- public API ----------------------------------------------------------


def transpose_song(song: Song) -> Song:
    """Transpose `song` in place from `song.key` to `song.preferred_key`.

    Does nothing if either key is missing or the two are equivalent.
    Updates `song.key` to the preferred key on success.
    """
    src = _normalize_key(song.key)
    tgt = _normalize_key(song.preferred_key)
    if not src or not tgt or src == tgt:
        return song

    if _is_minor(src) != _is_minor(tgt):
        raise TranspositionError(
            f"cannot transpose {song.filename} between major ({src}) "
            f"and minor ({tgt}) keys"
        )

    try:
        offset = _compute_offset(src, tgt)
    except Exception as e:
        print('Error {} in song {}'.format(str(e),str(song.filename)))
        raise

    prefer_sharp = _target_prefers_sharp(tgt)

    for section in song.sections:
        for line in section.lines:
            for chunk in line.chunks:
                if chunk.chord:
                    chunk.chord = transpose_chord(
                        chunk.chord, offset=offset, prefer_sharp=prefer_sharp,
                    )

    song.key = song.preferred_key
    return song


def transpose_chord(chord: str, *, offset: int, prefer_sharp: bool) -> str:
    """Transpose a single chord token by `offset` semitones.

    Unrecognized tokens (e.g. `NC` for "no chord", or anything that
    doesn't start with a valid note name) are passed through
    unchanged.
    """
    if offset == 0:
        return chord

    m = _CHORD_RE.match(chord)
    if m is None:
        return chord

    root_letter, root_acc, quality, bass_letter, bass_acc, bass_tail = m.groups()
    root_token = root_letter + (root_acc or "")
    if root_token not in NOTE_TO_PITCH:
        return chord

    new_root = _shift_note(root_token, offset, prefer_sharp)
    out = new_root + (quality or "")

    if bass_letter is not None:
        bass_token = bass_letter + (bass_acc or "")
        if bass_token in NOTE_TO_PITCH:
            new_bass = _shift_note(bass_token, offset, prefer_sharp)
            out += "/" + new_bass + (bass_tail or "")
        else:
            # Unrecognized bass token — leave it alone but emit the
            # transposed root.
            out += "/" + (bass_letter or "") + (bass_acc or "") + (bass_tail or "")

    return out


class TranspositionError(Exception):
    """Raised on impossible transpositions, e.g. major→minor mismatch."""


# --- internals -----------------------------------------------------------


def _normalize_key(key: str) -> str:
    """Trim whitespace and canonicalize case ('em' → 'Em', 'Bbm' stays)."""
    s = key.strip()
    if not s:
        return ""
    # First char uppercase; accidental lowercase; 'm' lowercase.
    out = s[0].upper()
    rest = s[1:]
    if rest.startswith(("b", "B", "#")):
        out += "b" if rest[0] in "bB" else "#"
        rest = rest[1:]
    if rest:
        # The remainder is "m" for minor, otherwise empty (or a
        # weirdly-written key tag — we leave it for the caller to
        # reject).
        out += rest.lower()
    return out


def _is_minor(key: str) -> bool:
    return key.lower().endswith("m")


def _key_root(key: str) -> str:
    """Strip the trailing 'm' (minor marker) from a normalized key."""
    return key[:-1] if _is_minor(key) else key


def _compute_offset(src: str, tgt: str) -> int:
    src_root = _key_root(src)
    tgt_root = _key_root(tgt)
    if src_root not in NOTE_TO_PITCH:
        raise TranspositionError(f"unrecognized source key: {src!r}")
    if tgt_root not in NOTE_TO_PITCH:
        raise TranspositionError(f"unrecognized target key: {tgt!r}")
    return (NOTE_TO_PITCH[tgt_root] - NOTE_TO_PITCH[src_root]) % 12


def _target_prefers_sharp(target_key: str) -> bool:
    """Should chord output use sharps (vs flats) for the given target?"""
    return _key_root(target_key) in SHARP_KEY_ROOTS


def _shift_note(note: str, offset: int, prefer_sharp: bool) -> str:
    pitch = (NOTE_TO_PITCH[note] + offset) % 12
    table = SHARP_NAMES if prefer_sharp else FLAT_NAMES
    return table[pitch]
