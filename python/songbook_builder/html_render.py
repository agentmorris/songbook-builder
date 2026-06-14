"""HTML renderer for the songbook.

Produces one of three page kinds from the same Jinja template:

  - full         a single page with the TOC followed by every song body
  - split_index  the TOC only, links pointing to per-song pages
  - split_song   one song body, no TOC

The renderer consumes the parsed-and-transposed `Song` model and a
`SongbookConfig`. It does NOT re-parse text; it only formats.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from jinja2 import Environment, PackageLoader, select_autoescape

from .config import SongbookConfig
from .model import Song
from .render_view import SongView, song_to_view


# --- renderer -----------------------------------------------------------


class HtmlRenderer:
    """Render a songbook's HTML output.

    Construct with a parsed/transposed song list and the songbook
    config; call `write(output_dir)` to produce all files. Static
    assets are copied separately by `assets.copy_assets`.
    """

    def __init__(self, config: SongbookConfig, songs: Iterable[Song]):
        self.config = config
        self.songs = list(songs)
        self.env = Environment(
            loader=PackageLoader("songbook_builder", "templates"),
            autoescape=select_autoescape(["html", "html.j2"]),
            trim_blocks=False,
            lstrip_blocks=False,
            keep_trailing_newline=True,
        )
        self.template = self.env.get_template("songbook.html.j2")
        self._views = [song_to_view(s) for s in self.songs]

    def render_full(self) -> str:
        return self.template.render(
            title=self.config.title,
            mode="full",
            include_toc=True,
            include_songs=True,
            show_header=True,
            songs=self._views,
            song_links_js=None,
        )

    def render_split_index(self) -> str:
        # Emit songLinks so the "random song" button works from the
        # index page. The index's TOC links are `s_<id>.html`, which
        # the JS auto-discovery (it only matches in-page `#s_` anchors)
        # would otherwise miss.
        links = [f"{v.html_id}.html" for v in self._views]
        return self.template.render(
            title=self.config.title,
            mode="split",
            include_toc=True,
            include_songs=False,
            show_header=True,
            songs=self._views,
            song_links_js=json.dumps(links),
        )

    def render_split_song(self, view: SongView) -> str:
        # The split-song page needs the songLinks array so the
        # "random song" button can pick another song to jump to.
        # No songbook header — each song page leads with the song
        # title, since the user navigated here specifically for it.
        links = [f"{v.html_id}.html" for v in self._views]
        return self.template.render(
            title=self.config.title,
            mode="split",
            include_toc=False,
            include_songs=True,
            show_header=False,
            songs=[view],
            song_links_js=json.dumps(links),
        )

    def write(self, output_dir: Path) -> None:
        """Write every HTML output for this songbook into `output_dir`.

        The single-page file is `<name>.html`. If `config.split` is
        true, also writes `<name>_split/index.html` plus one HTML
        file per song.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"{self.config.name}.html").write_text(
            self.render_full(), encoding="utf-8"
        )

        if self.config.split:
            split_dir = output_dir / f"{self.config.name}_split"
            split_dir.mkdir(parents=True, exist_ok=True)
            (split_dir / "index.html").write_text(
                self.render_split_index(), encoding="utf-8"
            )
            for view in self._views:
                (split_dir / f"{view.html_id}.html").write_text(
                    self.render_split_song(view), encoding="utf-8"
                )


