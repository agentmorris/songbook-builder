"""Render-agnostic view models for a song.

Both the HTML and PDF renderers consume the same view shape; the only
difference is how they emit characters once they have it. Putting the
model-to-view conversion here means smart-quote handling, leading-
comment extraction, tab joining, and stable-ID computation are
defined exactly once.

Strings in these views are already smart-quoted (`shape_text`). The
caller is responsible for any output-format-specific escaping
(autoescape in Jinja, or nothing for ReportLab).
"""

from __future__ import annotations

from dataclasses import dataclass

from .ids import song_id
from .model import Chunk, Line, Section, Song
from .text_shape import shape_text


@dataclass
class ChunkView:
    chord: str
    lyric: str


@dataclass
class LineView:
    kind: str  # 'lyric' | 'chord_only' | 'comment' | 'blank'
    chunks: list[ChunkView]
    text: str  # for kind='comment'


@dataclass
class BlockView:
    kind: str  # 'body' | 'chorus' | 'tab'
    lines: list[LineView]
    tab_text: str


@dataclass
class SongView:
    html_id: str
    display_title: str
    key: str
    subtitle: str
    song_comment: str
    body_blocks: list[BlockView]


def song_to_view(song: Song) -> SongView:
    """Build the renderable view of one parsed song."""
    song_comment, body_sections = _extract_leading_song_comment(song)
    blocks = [_section_to_block(s) for s in body_sections]
    return SongView(
        html_id=song_id(song.artist_from_filename, song.title_from_filename),
        display_title=f"{song.artist_from_filename} - {song.title_from_filename}",
        key=song.key,
        subtitle=song.subtitle,
        song_comment=song_comment,
        body_blocks=blocks,
    )


def _extract_leading_song_comment(song: Song) -> tuple[str, list[Section]]:
    """Pull the first body comment out of the first body section.

    Many songs lead with `{c:Originally in D, I play in A}`; the
    renderer treats that as a subtitle-style line under the song
    title, not as a stanza comment. Comments past the first one stay
    inline as `Line(kind='comment')`.
    """
    if not song.sections:
        return "", list(song.sections)

    new_sections: list[Section] = []
    pulled = ""
    pulled_done = False
    for sect in song.sections:
        if pulled_done or sect.kind != "body":
            new_sections.append(sect)
            continue
        new_lines: list[Line] = []
        for line in sect.lines:
            if pulled_done or line.kind == "blank":
                new_lines.append(line)
                continue
            if line.kind == "comment":
                pulled = shape_text(line.text)
                pulled_done = True
                continue
            new_lines.append(line)
            pulled_done = True
        new_sections.append(Section(kind=sect.kind, lines=new_lines))
    return pulled, new_sections


def _section_to_block(section: Section) -> BlockView:
    if section.kind == "tab":
        text = "\n".join(line.text for line in section.lines if line.kind == "tab")
        return BlockView(kind="tab", lines=[], tab_text=text)
    line_views = [_line_to_view(line) for line in section.lines]
    return BlockView(kind=section.kind, lines=line_views, tab_text="")


def _line_to_view(line: Line) -> LineView:
    if line.kind == "comment":
        shaped = shape_text(line.text)
        # `{c:}` (an empty comment tag) is the source author's way of
        # requesting a stanza-break spacer — render it as a blank line
        # rather than an invisible empty paragraph.
        if not shaped.strip():
            return LineView(kind="blank", chunks=[], text="")
        return LineView(kind="comment", chunks=[], text=shaped)
    if line.kind == "blank":
        return LineView(kind="blank", chunks=[], text="")
    chunks = [_chunk_to_view(c) for c in line.chunks]
    return LineView(kind=line.kind, chunks=chunks, text="")


def _chunk_to_view(chunk: Chunk) -> ChunkView:
    return ChunkView(
        chord=chunk.chord or "",
        lyric=shape_text(chunk.lyric),
    )
