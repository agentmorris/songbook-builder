"""PDF renderer for the songbook.

Uses ReportLab to lay out a book-style two-column PDF. Custom
Flowables handle the chord-above-lyric per-line drawing; the rest is
standard ReportLab Paragraph / Spacer / PageTemplate machinery.

Aesthetic decisions (fonts, margins, spacing) are tuned to "good
enough to evaluate visually." Visual polish lands in a later pass.

Pipeline:

  Song view ──► Flowable list (story)
  story        ──► BaseDocTemplate.multiBuild()  → primary PDF bytes
  + cover.pdf? ──► pypdf concatenate → final <name>.pdf
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Preformatted,
    Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents

from .config import PdfConfig, SongbookConfig
from .model import Song
from .render_view import BlockView, LineView, SongView, song_to_view


# --- styling ------------------------------------------------------------


@dataclass
class _Styles:
    """All the per-element font/size/colour knobs in one place.

    The PDF is designed for black-and-white printing: text is black,
    and the only non-black tones are grays (which print cleanly as
    grays). No hue is used to carry meaning.
    """

    chord_font: str = "Helvetica-Bold"
    chord_size: float = 8.0
    chord_color: colors.Color = field(default_factory=lambda: colors.black)
    chord_pad: float = 3.0  # trailing pad to keep adjacent chords distinct

    lyric_font: str = "Times-Roman"
    lyric_size: float = 10.0
    lyric_color: colors.Color = field(default_factory=lambda: colors.black)

    # Vertical spacing within one visual line.
    chord_row_height: float = 9.5
    lyric_row_height: float = 12.0
    line_height: float = 22.0  # chord_row + lyric_row + small gap

    # A chord-only line (chords + transition markers, no lyric) is a
    # single inline row, so it needs much less height than a stacked
    # chord-above-lyric line.
    chord_only_row_height: float = 14.0

    # Within a visual line: where do the chord and lyric baselines sit
    # measured from the bottom of the line box?
    lyric_baseline_offset: float = 2.0
    chord_baseline_offset: float = 14.0

    title_font: str = "Helvetica-Bold"
    title_size: float = 13.0

    subtitle_font: str = "Helvetica-Oblique"
    subtitle_size: float = 9.0
    subtitle_color: colors.Color = field(default_factory=lambda: colors.HexColor("#555555"))

    comment_font: str = "Times-Italic"
    comment_size: float = 9.0
    comment_color: colors.Color = field(default_factory=lambda: colors.HexColor("#333333"))

    tab_font: str = "Courier"
    tab_size: float = 8.0

    # Chorus marking. Verse and chorus lyrics share the same left
    # alignment; the chorus is marked by a thin vertical rule sitting
    # `chorus_bar_offset` points to the LEFT of that shared alignment.
    chorus_bar_color: colors.Color = field(default_factory=lambda: colors.black)
    chorus_bar_width: float = 0.6
    chorus_bar_offset: float = 6.0

    # Running header (TOC pages only).
    header_font: str = "Helvetica-Oblique"
    header_size: float = 8.0
    header_color: colors.Color = field(default_factory=lambda: colors.HexColor("#777777"))

    # Page-number footer (song pages only).
    footer_font: str = "Helvetica"
    footer_size: float = 8.0
    footer_color: colors.Color = field(default_factory=lambda: colors.HexColor("#888888"))


# --- custom flowables --------------------------------------------------


class _LyricLineFlowable(Flowable):
    """Render one parsed lyric line as a chord-row + lyric-row strip.

    Wraps to multiple visual rows when total chunk width exceeds the
    column width. The wrap is at chunk boundaries so a chord stays
    over its anchor lyric fragment.
    """

    def __init__(self, line: LineView, styles: _Styles, *, in_chorus: bool = False):
        super().__init__()
        self.line = line
        self.styles = styles
        self.in_chorus = in_chorus
        # Per-chunk layout, filled in by wrap(): each entry is
        # (chord, lyric_text, lyric_dx, chunk_width).
        #  - lyric_text:  the lyric with any leading-space marker removed
        #  - lyric_dx:    x offset of the lyric relative to the chunk's
        #                 left edge — 0 normally, or the chord width when
        #                 the chord is offset before the next word
        self._layout: list[tuple[str, str, float, float]] = []
        self._visual_lines: list[list[int]] = []
        self.width: float = 0
        self.height: float = 0

    def wrap(self, availWidth, availHeight):
        s = self.styles
        # Chorus and verse lyrics share the same left alignment, so the
        # available width is the full column for both.
        avail = availWidth

        self._layout = []
        for c in self.line.chunks:
            chord_w = (
                pdfmetrics.stringWidth(c.chord, s.chord_font, s.chord_size) + s.chord_pad
                if c.chord else 0.0
            )
            # A single leading space on the lyric means "the chord sits
            # before the next word, not above it". Strip the marker
            # space; when the chunk has a chord, shift the lyric right
            # past the chord so the word clears it.
            has_lead = c.lyric.startswith(" ")
            lyric_text = c.lyric[1:] if has_lead else c.lyric
            lyric_w = pdfmetrics.stringWidth(lyric_text, s.lyric_font, s.lyric_size)

            if has_lead and c.chord:
                lyric_dx = chord_w
                chunk_w = chord_w + lyric_w
            else:
                lyric_dx = 0.0
                chunk_w = max(chord_w, lyric_w)
            self._layout.append((c.chord, lyric_text, lyric_dx, chunk_w))

        # Pack chunks into visual lines (greedy).
        vlines: list[list[int]] = []
        current: list[int] = []
        used = 0.0
        for i, (_, _, _, chunk_w) in enumerate(self._layout):
            if current and used + chunk_w > avail:
                vlines.append(current)
                current = []
                used = 0.0
            current.append(i)
            used += chunk_w
        if current:
            vlines.append(current)
        self._visual_lines = vlines or [[]]

        self.width = availWidth
        self.height = s.line_height * len(self._visual_lines)
        return self.width, self.height

    def draw(self):
        s = self.styles
        canvas = self.canv
        h = s.line_height
        y_top = self.height

        for vline in self._visual_lines:
            y_top -= h
            # Draw the chord row first, then the lyric row.
            x = 0.0
            for idx in vline:
                chord, lyric_text, lyric_dx, chunk_w = self._layout[idx]
                if chord:
                    canvas.setFont(s.chord_font, s.chord_size)
                    canvas.setFillColor(s.chord_color)
                    canvas.drawString(x, y_top + s.chord_baseline_offset, chord)
                if lyric_text:
                    canvas.setFont(s.lyric_font, s.lyric_size)
                    canvas.setFillColor(s.lyric_color)
                    canvas.drawString(
                        x + lyric_dx, y_top + s.lyric_baseline_offset, lyric_text,
                    )
                x += chunk_w

            if self.in_chorus:
                # The marking rule sits just left of the shared lyric
                # alignment, in the column's left padding.
                bar_x = -s.chorus_bar_offset
                canvas.setStrokeColor(s.chorus_bar_color)
                canvas.setLineWidth(s.chorus_bar_width)
                canvas.line(bar_x, y_top, bar_x, y_top + h)


class _ChordOnlyLineFlowable(Flowable):
    """A line with no lyric text — chord tokens plus optional
    transition markers like arrows (`[E] [D] --> [A]`).

    Rendered as a single inline row (chord, marker, chord, marker,
    ...), not the chord-above-lyric stack used for true lyric lines,
    so a wide chord name doesn't visually swallow its trailing
    marker. Wraps to the column width at chunk boundaries.
    """

    def __init__(self, line: LineView, styles: _Styles, *, in_chorus: bool = False):
        super().__init__()
        self.line = line
        self.styles = styles
        self.in_chorus = in_chorus
        self._chunk_widths: list[float] = []
        self._visual_lines: list[list[int]] = []
        self.width: float = 0
        self.height: float = 0

    def _chunk_width(self, chunk) -> float:
        s = self.styles
        w = 0.0
        if chunk.chord:
            w += pdfmetrics.stringWidth(chunk.chord, s.chord_font, s.chord_size)
            w += s.chord_pad
        if chunk.lyric:
            w += pdfmetrics.stringWidth(chunk.lyric, s.lyric_font, s.lyric_size)
        return w

    def wrap(self, availWidth, availHeight):
        s = self.styles
        self._chunk_widths = [self._chunk_width(c) for c in self.line.chunks]

        vlines: list[list[int]] = []
        current: list[int] = []
        used = 0.0
        for i, w in enumerate(self._chunk_widths):
            if current and used + w > availWidth:
                vlines.append(current)
                current = []
                used = 0.0
            current.append(i)
            used += w
        if current:
            vlines.append(current)
        self._visual_lines = vlines or [[]]

        self.width = availWidth
        self.height = s.chord_only_row_height * len(self._visual_lines)
        return self.width, self.height

    def draw(self):
        s = self.styles
        c = self.canv
        row_h = s.chord_only_row_height
        y_top = self.height

        for vline in self._visual_lines:
            y_top -= row_h
            baseline = y_top + s.lyric_baseline_offset
            x = 0.0
            for idx in vline:
                chunk = self.line.chunks[idx]
                if chunk.chord:
                    c.setFont(s.chord_font, s.chord_size)
                    c.setFillColor(s.chord_color)
                    c.drawString(x, baseline, chunk.chord)
                    x += pdfmetrics.stringWidth(chunk.chord, s.chord_font, s.chord_size)
                    x += s.chord_pad
                if chunk.lyric:
                    c.setFont(s.lyric_font, s.lyric_size)
                    c.setFillColor(s.lyric_color)
                    c.drawString(x, baseline, chunk.lyric)
                    x += pdfmetrics.stringWidth(chunk.lyric, s.lyric_font, s.lyric_size)

            if self.in_chorus:
                bar_x = -s.chorus_bar_offset
                c.setStrokeColor(s.chorus_bar_color)
                c.setLineWidth(s.chorus_bar_width)
                c.line(bar_x, y_top, bar_x, y_top + row_h)


class _ChorusGapFlowable(Flowable):
    """A blank-line spacer inside a chorus.

    Behaves like a `Spacer` but also draws the chorus marking rule
    across its height, so a stanza break within a `{soc}`/`{eoc}`
    block doesn't leave a gap in the vertical line.
    """

    def __init__(self, height: float, styles: _Styles):
        super().__init__()
        self.styles = styles
        self.width = 0.0
        self.height = height

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        s = self.styles
        bar_x = -s.chorus_bar_offset
        c = self.canv
        c.setStrokeColor(s.chorus_bar_color)
        c.setLineWidth(s.chorus_bar_width)
        c.line(bar_x, 0, bar_x, self.height)


class _SongTitleFlowable(Flowable):
    """Bold song title + optional italic subtitle.

    On draw, registers a PDF bookmark and emits a `TOCEntry`
    notification so the optional `TableOfContents` flowable can pick
    it up across passes.
    """

    def __init__(
        self,
        view: SongView,
        styles: _Styles,
        *,
        toc_level: int = 0,
        song_index: int = 0,
    ):
        super().__init__()
        self.view = view
        self.styles = styles
        self.toc_level = toc_level
        self.song_index = song_index
        self.width = 0
        self.height = 0

    def wrap(self, availWidth, availHeight):
        s = self.styles
        self.width = availWidth
        # Title is one row; height = title row + small gap. Subtitle
        # (if any) sits on the same row to the right, so no extra height.
        self.height = s.title_size + 6
        return self.width, self.height

    def draw(self):
        s = self.styles
        c = self.canv
        c.bookmarkHorizontal(self.view.html_id, 0, self.height)
        c.setFont(s.title_font, s.title_size)
        c.setFillColor(colors.black)
        c.drawString(0, 3, self.view.display_title)
        if self.view.subtitle:
            x = pdfmetrics.stringWidth(self.view.display_title, s.title_font, s.title_size) + 6
            c.setFont(s.subtitle_font, s.subtitle_size)
            c.setFillColor(s.subtitle_color)
            c.drawString(x, 3, f"({self.view.subtitle})")


class _CommentFlowable(Flowable):
    """An italic comment line (either a header comment or inline).

    Wraps to the column width — a long comment flows onto as many
    visual lines as it needs rather than overrunning the column.
    """

    def __init__(self, text: str, styles: _Styles, *, in_chorus: bool = False):
        super().__init__()
        self.text = text
        self.styles = styles
        self.in_chorus = in_chorus
        self._lines: list[str] = []
        self.width = 0
        self.height = 0

    def _line_height(self) -> float:
        return self.styles.comment_size + 3

    def wrap(self, availWidth, availHeight):
        s = self.styles
        self.width = availWidth
        self._lines = _wrap_text(
            self.text, s.comment_font, s.comment_size, availWidth,
        )
        self.height = self._line_height() * len(self._lines) + 2
        return self.width, self.height

    def draw(self):
        s = self.styles
        c = self.canv
        c.setFont(s.comment_font, s.comment_size)
        c.setFillColor(s.comment_color)
        line_h = self._line_height()
        y = self.height - line_h
        for visual_line in self._lines:
            c.drawString(0, y + 2, visual_line)
            y -= line_h

        # A comment inside a chorus is still part of the chorus — keep
        # the marking rule continuous across it.
        if self.in_chorus:
            bar_x = -s.chorus_bar_offset
            c.setStrokeColor(s.chorus_bar_color)
            c.setLineWidth(s.chorus_bar_width)
            c.line(bar_x, 0, bar_x, self.height)


class _FullPageBlank(Flowable):
    """An invisible flowable that consumes a whole column.

    Placed (followed by a PageBreak) to insert a deliberate blank
    page — used by the odd-page-starts logic to push a multi-page
    song onto a left-hand page.
    """

    def wrap(self, availWidth, availHeight):
        return (availWidth, availHeight)

    def draw(self):
        pass


# --- renderer ----------------------------------------------------------


class PdfRenderer:
    """Render a songbook's PDF output.

    Construct with a parsed/transposed song list and the songbook
    config; call `write(output_dir)` to produce `<name>.pdf`.
    """

    def __init__(self, config: SongbookConfig, songs: Iterable[Song]):
        self.config = config
        self.pdf_cfg: PdfConfig = config.pdf
        self.songs = list(songs)
        self.views = [song_to_view(s) for s in self.songs]
        self.styles = _Styles()

    def write(self, output_dir: Path, *, root: Path | None = None) -> Path:
        """Render the PDF. `root` is the directory that a relative cover
        path in `pdf.cover` is resolved against (the songbook data dir)."""
        output_dir.mkdir(parents=True, exist_ok=True)
        out_path = output_dir / f"{self.config.name}.pdf"

        cover_path = self._resolve_cover(root)
        cover_pages = _count_pdf_pages(cover_path) if cover_path is not None else 0

        # When odd_page_starts is enabled, a measurement build tells us
        # how many pages each song occupies; from that we decide which
        # songs need a leading blank page so multi-page songs open on a
        # left-hand page.
        blank_before: frozenset[int] = frozenset()
        if self.pdf_cfg.odd_page_starts:
            blank_before = self._plan_odd_page_starts(cover_pages)

        body_buf = io.BytesIO()
        self._build_body(body_buf, blank_before=blank_before)
        body_bytes = body_buf.getvalue()

        if cover_path is not None:
            out_path.write_bytes(_prepend_cover(cover_path, body_bytes))
        else:
            out_path.write_bytes(body_bytes)

        return out_path

    def _plan_odd_page_starts(self, cover_pages: int) -> frozenset[int]:
        """Decide which songs need a blank page inserted before them.

        Runs a measurement build (no blanks), reads each song's page
        count, then walks the songs in order — accounting for blanks
        added to earlier songs — to find the multi-page songs that
        would otherwise open on a right-hand page.

        Page parity follows the legacy convention: pages are counted
        zero-indexed with the cover as index 0, and a multi-page song
        must start on an ODD zero-indexed page (the page that sits on
        the left when the book is bound).
        """
        measure_buf = io.BytesIO()
        doc = self._build_body(measure_buf)
        starts: dict[int, int] = doc.song_start_pages
        total_pages: int = doc.page
        n = len(self.views)
        if not starts or n == 0:
            return frozenset()

        # song 0 starts right after the TOC (ReportLab page 1 if no TOC).
        toc_pages = starts.get(0, 1) - 1
        song_pages: list[int] = []
        for i in range(n):
            start_i = starts[i]
            if i + 1 < n:
                song_pages.append(starts[i + 1] - start_i)
            else:
                song_pages.append(total_pages - start_i + 1)

        blank_before: set[int] = set()
        # zero-indexed page (cover counted) where the next song starts.
        zidx = cover_pages + toc_pages
        for i in range(n):
            if song_pages[i] > 1 and zidx % 2 == 0:
                # Even zero-index = right-hand page; push the song over.
                blank_before.add(i)
                zidx += 1
            zidx += song_pages[i]
        return frozenset(blank_before)

    def _resolve_cover(self, root: Path | None) -> Path | None:
        cover = self.pdf_cfg.cover
        if cover is None:
            return None
        if not cover.is_absolute() and root is not None:
            cover = root / cover
        if not cover.is_file():
            # Surface as a hard failure: if the user configured a cover,
            # silently dropping it is the kind of "build looks fine but
            # output is wrong" failure we want to avoid.
            raise FileNotFoundError(
                f"cover PDF not found for songbook '{self.config.name}': {cover}"
            )
        return cover

    def _build_body(
        self, out: io.BytesIO, *, blank_before: frozenset[int] = frozenset(),
    ) -> "_SongbookDocTemplate":
        page_size = letter if self.pdf_cfg.page_size == "letter" else A4
        margin = 0.5 * inch
        gutter = 0.3 * inch
        header_reserve = 0.3 * inch
        page_w, page_h = page_size
        col_w = (page_w - 2 * margin - gutter) / 2
        styles = self.styles
        title = _strip_html_entities(self.config.title)

        def make_frames(top_reserve: float) -> list[Frame]:
            h = page_h - 2 * margin - top_reserve
            return [
                Frame(margin, margin, col_w, h, id="c0",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
                Frame(margin + col_w + gutter, margin, col_w, h, id="c1",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
            ]

        def draw_toc_header(c: Canvas, _doc) -> None:
            """Running header — TOC pages only."""
            c.saveState()
            c.setFont(styles.header_font, styles.header_size)
            c.setFillColor(styles.header_color)
            c.drawCentredString(page_w / 2, page_h - margin + 6, title)
            c.setStrokeColor(styles.header_color)
            c.setLineWidth(0.3)
            c.line(margin, page_h - margin - 2, page_w - margin, page_h - margin - 2)
            c.restoreState()

        def draw_song_footer(c: Canvas, doc) -> None:
            """Subtle page number — song pages only. No header/footer
            chrome beyond this number."""
            c.saveState()
            c.setFont(styles.footer_font, styles.footer_size)
            c.setFillColor(styles.footer_color)
            c.drawCentredString(page_w / 2, margin - 20, str(doc.page))
            c.restoreState()

        # TOC pages reserve space at the top for the running header;
        # song pages have no header, so their columns start right
        # below the page margin.
        toc_template = PageTemplate(
            id="toc", frames=make_frames(header_reserve), onPage=draw_toc_header,
        )
        song_template = PageTemplate(
            id="song", frames=make_frames(0.0), onPage=draw_song_footer,
        )

        # The first template in the list is used for page 1: the TOC
        # template when there's a TOC, otherwise the song template.
        if self.pdf_cfg.toc:
            templates = [toc_template, song_template]
        else:
            templates = [song_template, toc_template]

        doc = _SongbookDocTemplate(
            out,
            pagesize=page_size,
            pageTemplates=templates,
            title=title,
            leftMargin=margin, rightMargin=margin,
            topMargin=margin, bottomMargin=margin,
        )

        story = self._build_story(blank_before)
        # multiBuild runs as many passes as the TOC needs to converge.
        doc.multiBuild(story)
        return doc

    def _build_story(self, blank_before: frozenset[int] = frozenset()) -> list:
        story: list = []

        if self.pdf_cfg.toc:
            story.extend(self._build_toc())

        for i, view in enumerate(self.views):
            # Every song starts on a fresh page. The first song doesn't
            # need a leading break because it follows the TOC's own
            # trailing PageBreak (or starts on page 1 if no TOC).
            if i > 0:
                story.append(PageBreak())
            # odd_page_starts: a deliberate blank page before this song.
            if i in blank_before:
                story.append(_FullPageBlank())
                story.append(PageBreak())
            story.extend(self._build_song_flowables(view, i))

        return story

    def _build_toc(self) -> list:
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle(
                name="TOCEntry0",
                fontName=self.styles.lyric_font,
                fontSize=9.0,
                leftIndent=0,
                firstLineIndent=0,
                spaceBefore=0,
                leading=11,
            ),
        ]

        # The songbook title already appears in the TOC running header,
        # so it isn't repeated at the top of the first column here.
        # After the TOC, switch to the song page template (no header,
        # page-number footer). NextPageTemplate takes effect on the
        # page break that follows it.
        return [toc, NextPageTemplate("song"), PageBreak()]

    def _build_song_flowables(self, view: SongView, song_index: int) -> list:
        flowables: list = [
            _SongTitleFlowable(view, self.styles, song_index=song_index)
        ]
        if view.song_comment:
            flowables.append(_CommentFlowable(view.song_comment, self.styles))
        for block in view.body_blocks:
            flowables.extend(self._build_block_flowables(block))
        return flowables

    def _build_block_flowables(self, block: BlockView) -> list:
        if block.kind == "tab":
            return [
                Preformatted(
                    block.tab_text,
                    ParagraphStyle(
                        name="tab", fontName=self.styles.tab_font,
                        fontSize=self.styles.tab_size, leading=self.styles.tab_size + 1,
                    ),
                ),
                Spacer(0, 4),
            ]

        in_chorus = block.kind == "chorus"
        out: list = []
        for line in block.lines:
            if line.kind == "blank":
                # A blank line inside a chorus is still part of the
                # chorus — keep the marking rule continuous through it.
                if in_chorus:
                    out.append(_ChorusGapFlowable(6, self.styles))
                else:
                    out.append(Spacer(0, 6))
            elif line.kind == "comment":
                out.append(_CommentFlowable(line.text, self.styles, in_chorus=in_chorus))
            elif line.kind == "chord_only":
                out.append(_ChordOnlyLineFlowable(line, self.styles, in_chorus=in_chorus))
            else:
                out.append(_LyricLineFlowable(line, self.styles, in_chorus=in_chorus))
        return out


# --- doc template -------------------------------------------------------


class _SongbookDocTemplate(BaseDocTemplate):
    """BaseDocTemplate that tracks per-song page positions.

    Two jobs, both done from `afterFlowable` (where the page number
    is known, unlike inside a Flowable's `draw()`):

      - emit a `TOCEntry` notification for the `TableOfContents`
      - record the start page of each song into `song_start_pages`,
        which the odd-page-starts planner reads back
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.song_start_pages: dict[int, int] = {}

    def afterFlowable(self, flowable):
        if isinstance(flowable, _SongTitleFlowable):
            self.notify(
                "TOCEntry",
                (
                    flowable.toc_level,
                    flowable.view.display_title,
                    self.page,
                    flowable.view.html_id,
                ),
            )
            self.song_start_pages[flowable.song_index] = self.page


# --- helpers ----------------------------------------------------------


def _wrap_text(text: str, font: str, size: float, max_width: float) -> list[str]:
    """Greedy word-wrap `text` to fit `max_width`.

    A word longer than the column on its own is left on its own line
    (it overflows rather than being broken mid-word) — that matches
    how lyric lines overflow, and keeps the wrap predictable.
    """
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else current + " " + word
        if not current or pdfmetrics.stringWidth(trial, font, size) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _strip_html_entities(s: str) -> str:
    """Convert the handful of HTML entities used in YAML titles into
    plain Unicode so they render as glyphs in the PDF, not literal
    `&rsquo;`-style text."""
    import html as _html
    return _html.unescape(s)


def _count_pdf_pages(pdf_path: Path) -> int:
    """Return the page count of an existing PDF file."""
    from pypdf import PdfReader

    return len(PdfReader(str(pdf_path)).pages)


def _prepend_cover(cover_pdf: Path, body_bytes: bytes) -> bytes:
    """Prepend `cover_pdf` to a freshly-rendered body PDF."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    cover_reader = PdfReader(str(cover_pdf))
    for page in cover_reader.pages:
        writer.add_page(page)
    body_reader = PdfReader(io.BytesIO(body_bytes))
    for page in body_reader.pages:
        writer.add_page(page)
    out_buf = io.BytesIO()
    writer.write(out_buf)
    return out_buf.getvalue()
