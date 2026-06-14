"""Load and validate `songbooks.yaml`.

The YAML file defines every songbook the pipeline knows how to build.
See `python-reimplementation-plan.md` for the full schema. Validation
is strict: any unknown field, missing required field, or unsupported
selector type causes a `ConfigError` to be raised at load time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


class ConfigError(Exception):
    """Raised when `songbooks.yaml` is malformed or contains unknown fields."""


# --- selector configs ----------------------------------------------------


@dataclass
class RegexSelector:
    pattern: str

    type: str = "regex"


@dataclass
class TagSelector:
    value: str

    type: str = "tag"


@dataclass
class ArtistSelector:
    value: str

    type: str = "artist"


@dataclass
class YearRangeSelector:
    start: int
    end: int

    type: str = "year_range"


@dataclass
class ListSelector:
    file: Path

    type: str = "list"


Selector = (
    RegexSelector
    | TagSelector
    | ArtistSelector
    | YearRangeSelector
    | ListSelector
)


# --- songbook config -----------------------------------------------------


@dataclass
class SubtitleConfig:
    """Per-song subtitle source.

    The selector reads the value of `tag` from each song. If that tag
    is absent or empty, it falls back to `fallback_tag`. For songs
    added by the cover-artist second pass, the subtitle is always the
    literal string "cover" regardless of this config.
    """

    tag: str = ""
    fallback_tag: str = ""


@dataclass
class PdfConfig:
    enabled: bool = True
    cover: Optional[Path] = None
    toc: bool = False
    odd_page_starts: bool = False
    page_size: str = "letter"  # 'letter' | 'a4'


@dataclass
class SongbookConfig:
    name: str
    title: str
    selector: Selector
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)
    split: bool = False
    html: bool = True
    pdf: PdfConfig = field(default_factory=PdfConfig)


@dataclass
class Config:
    """Top-level config loaded from `songbooks.yaml`."""

    songbooks: list[SongbookConfig]
    source_path: Path  # path of the YAML file this came from, for error messages

    def find(self, name: str) -> SongbookConfig:
        for s in self.songbooks:
            if s.name == name:
                return s
        raise KeyError(f"no songbook named '{name}' in {self.source_path}")


# --- loader --------------------------------------------------------------


_SELECTOR_FIELDS = {
    "regex": {"type", "pattern"},
    "tag": {"type", "value"},
    "artist": {"type", "value"},
    "year_range": {"type", "start", "end"},
    "list": {"type", "file"},
}

_SONGBOOK_FIELDS = {
    "name", "title", "selector", "subtitle", "split", "html", "pdf",
}

_PDF_FIELDS = {"enabled", "cover", "toc", "odd_page_starts", "page_size"}

_SUBTITLE_FIELDS = {"tag", "fallback_tag"}


def load_config(path: Path) -> Config:
    """Load and validate `songbooks.yaml`."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise ConfigError(f"config file not found: {path}") from e

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML parse error in {path}: {e}") from e

    if not isinstance(data, dict) or "songbooks" not in data:
        raise ConfigError(f"{path}: top-level must be a mapping with a 'songbooks' key")

    raw_books = data["songbooks"]
    if not isinstance(raw_books, list) or not raw_books:
        raise ConfigError(f"{path}: 'songbooks' must be a non-empty list")

    songbooks: list[SongbookConfig] = []
    seen_names: set[str] = set()
    for i, raw in enumerate(raw_books):
        book = _parse_songbook(raw, where=f"{path} songbooks[{i}]")
        if book.name in seen_names:
            raise ConfigError(f"{path}: duplicate songbook name '{book.name}'")
        seen_names.add(book.name)
        songbooks.append(book)

    return Config(songbooks=songbooks, source_path=path)


def _parse_songbook(raw: dict, where: str) -> SongbookConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a mapping")

    unknown = set(raw.keys()) - _SONGBOOK_FIELDS
    if unknown:
        raise ConfigError(f"{where}: unknown field(s) {sorted(unknown)}")

    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise ConfigError(f"{where}: 'name' must be a non-empty string")
    title = raw.get("title")
    if not isinstance(title, str) or not title:
        raise ConfigError(f"{where}: 'title' must be a non-empty string")

    if "selector" not in raw:
        raise ConfigError(f"{where}: missing 'selector'")
    selector = _parse_selector(raw["selector"], where=f"{where}.selector")

    subtitle = _parse_subtitle(raw.get("subtitle"), where=f"{where}.subtitle")
    pdf = _parse_pdf(raw.get("pdf"), where=f"{where}.pdf")

    return SongbookConfig(
        name=name,
        title=title,
        selector=selector,
        subtitle=subtitle,
        split=bool(raw.get("split", False)),
        html=bool(raw.get("html", True)),
        pdf=pdf,
    )


def _parse_selector(raw, where: str) -> Selector:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a mapping")

    sel_type = raw.get("type")
    if sel_type not in _SELECTOR_FIELDS:
        raise ConfigError(
            f"{where}: 'type' must be one of {sorted(_SELECTOR_FIELDS)}, got {sel_type!r}"
        )

    allowed = _SELECTOR_FIELDS[sel_type]
    unknown = set(raw.keys()) - allowed
    if unknown:
        raise ConfigError(f"{where}: unknown field(s) for type={sel_type}: {sorted(unknown)}")

    if sel_type == "regex":
        pattern = raw.get("pattern")
        if not isinstance(pattern, str):
            raise ConfigError(f"{where}: 'pattern' must be a string")
        return RegexSelector(pattern=pattern)
    if sel_type == "tag":
        value = raw.get("value")
        if not isinstance(value, str) or not value:
            raise ConfigError(f"{where}: 'value' must be a non-empty string")
        return TagSelector(value=value)
    if sel_type == "artist":
        value = raw.get("value")
        if not isinstance(value, str) or not value:
            raise ConfigError(f"{where}: 'value' must be a non-empty string")
        return ArtistSelector(value=value)
    if sel_type == "year_range":
        start = raw.get("start")
        end = raw.get("end")
        if not isinstance(start, int) or not isinstance(end, int):
            raise ConfigError(f"{where}: 'start' and 'end' must be integers")
        if start > end:
            raise ConfigError(f"{where}: 'start' ({start}) > 'end' ({end})")
        return YearRangeSelector(start=start, end=end)
    if sel_type == "list":
        file = raw.get("file")
        if not isinstance(file, str) or not file:
            raise ConfigError(f"{where}: 'file' must be a non-empty string")
        return ListSelector(file=Path(file))

    # Unreachable — covered by the type check above.
    raise ConfigError(f"{where}: unhandled selector type {sel_type!r}")


def _parse_subtitle(raw, where: str) -> SubtitleConfig:
    if raw is None:
        return SubtitleConfig()
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a mapping or null")
    unknown = set(raw.keys()) - _SUBTITLE_FIELDS
    if unknown:
        raise ConfigError(f"{where}: unknown field(s) {sorted(unknown)}")
    return SubtitleConfig(
        tag=str(raw.get("tag", "") or ""),
        fallback_tag=str(raw.get("fallback_tag", "") or ""),
    )


def _parse_pdf(raw, where: str) -> PdfConfig:
    if raw is None:
        return PdfConfig()
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a mapping or null")
    unknown = set(raw.keys()) - _PDF_FIELDS
    if unknown:
        raise ConfigError(f"{where}: unknown field(s) {sorted(unknown)}")
    cover_raw = raw.get("cover")
    cover = Path(cover_raw) if cover_raw else None
    page_size = str(raw.get("page_size", "letter")).lower()
    if page_size not in {"letter", "a4"}:
        raise ConfigError(f"{where}: 'page_size' must be 'letter' or 'a4', got {page_size!r}")
    return PdfConfig(
        enabled=bool(raw.get("enabled", True)),
        cover=cover,
        toc=bool(raw.get("toc", False)),
        odd_page_starts=bool(raw.get("odd_page_starts", False)),
        page_size=page_size,
    )
