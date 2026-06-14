"""Command-line entry point for songbook_builder.

Implemented subcommands:

  validate     Parse every song and report any validation issues.
  list         List every songbook configured in songbooks.yaml.
  list-songs   List songs (optionally filtered to a single songbook).

Later phases add `build`.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

from .assets import copy_assets
from .config import ConfigError, SongbookConfig, load_config
from .errors import ValidationError
from .html_render import HtmlRenderer
from .parser import parse_directory
from .pdf_render import PdfRenderer
from .selector import SelectorError, select_for_songbook
from .transpose import transpose_song


# Name of the optional, gitignored file (at the code-repo root) that
# points the tool at the songbook *data* directory.
_LOCAL_CONFIG_NAME = "songbook.local.yaml"


class DataRootError(Exception):
    """Raised when the songbook data directory can't be located."""


def _code_root() -> Path:
    """Root of the songbook-generator *code* repo.

    The package lives at `<code_root>/python/songbook_builder`, so the
    code root is two parents up from this file. This is only used to
    locate the optional local config file; the song *data* lives
    elsewhere (see `_data_root`).
    """
    return Path(__file__).resolve().parents[2]


def _data_root_help() -> str:
    return (
        "songbook data directory is not configured.\n"
        "The code repo does not contain the songs; point the tool at the\n"
        "data folder that holds songs/, songbooks/, and songbooks.yaml in\n"
        "any one of these ways:\n"
        f"  1. create {_code_root() / _LOCAL_CONFIG_NAME} containing:\n"
        "         data_dir: C:/path/to/songbook-data\n"
        "  2. set the SONGBOOK_DATA_DIR environment variable\n"
        "  3. pass --data-dir C:/path/to/songbook-data"
    )


def _data_root_raw(args: argparse.Namespace) -> str | None:
    """The configured data directory as a raw string, or None.

    Resolution order: --data-dir, then SONGBOOK_DATA_DIR, then the
    `data_dir:` key in the local config file.
    """
    if getattr(args, "data_dir", None):
        return args.data_dir
    env = os.environ.get("SONGBOOK_DATA_DIR")
    if env:
        return env
    local = _code_root() / _LOCAL_CONFIG_NAME
    if local.is_file():
        try:
            data = yaml.safe_load(local.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            raise DataRootError(f"could not parse {local}: {e}") from e
        if isinstance(data, dict) and data.get("data_dir"):
            return str(data["data_dir"])
    return None


def _data_root(args: argparse.Namespace) -> Path:
    """Locate the songbook data directory, or raise `DataRootError`."""
    raw = _data_root_raw(args)
    if raw is None:
        raise DataRootError(_data_root_help())
    path = Path(raw).expanduser()
    if not path.is_dir():
        raise DataRootError(
            f"configured data directory does not exist: {path}\n\n"
            + _data_root_help()
        )
    return path


def _songs_dir(args: argparse.Namespace) -> Path:
    if args.songs_dir:
        return Path(args.songs_dir)
    return _data_root(args) / "songs"


def _config_path(args: argparse.Namespace) -> Path:
    if args.config:
        return Path(args.config)
    return _data_root(args) / "songbooks.yaml"


def _output_root(args: argparse.Namespace) -> Path:
    if args.output_dir:
        return Path(args.output_dir)
    return _data_root(args) / "output"


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        songs_dir = _songs_dir(args)
    except DataRootError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not songs_dir.is_dir():
        print(f"error: songs directory not found: {songs_dir}", file=sys.stderr)
        return 2

    try:
        songs, issues = parse_directory(songs_dir, strict=False)
    except ValidationError as e:
        for issue in e.issues:
            print(issue.format(), file=sys.stderr)
        return 1

    if issues:
        for issue in issues:
            print(issue.format(), file=sys.stderr)
        print(
            f"\n{len(issues)} issue(s) in {len(songs)} song(s)",
            file=sys.stderr,
        )
        return 1

    print(f"OK -- {len(songs)} song(s), 0 issues")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    try:
        config = load_config(_config_path(args))
    except DataRootError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    for book in config.songbooks:
        sel = book.selector
        sel_desc = _selector_desc(sel)
        print(f"{book.name:24s} {sel_desc:32s} {book.title}")
    return 0


def cmd_list_songs(args: argparse.Namespace) -> int:
    try:
        songs_dir = _songs_dir(args)
    except DataRootError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    songs, issues = parse_directory(songs_dir, strict=False)
    if issues:
        print(
            f"warning: {len(issues)} validation issue(s) — run `validate` for details",
            file=sys.stderr,
        )

    if args.songbook is None:
        for s in songs:
            print(s.filename)
        return 0

    try:
        config_path = _config_path(args)
        config = load_config(config_path)
        book = config.find(args.songbook)
    except DataRootError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except (ConfigError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    try:
        selected = select_for_songbook(songs, book, root=config_path.parent)
    except SelectorError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    for s in selected:
        if s.subtitle:
            print(f"{s.filename}\t[{s.subtitle}]")
        else:
            print(s.filename)
    print(f"\n{len(selected)} song(s) in '{book.name}'", file=sys.stderr)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    try:
        songs_dir = _songs_dir(args)
        config_path = _config_path(args)
        output_root = _output_root(args)
    except DataRootError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if not songs_dir.is_dir():
        print(f"error: songs directory not found: {songs_dir}", file=sys.stderr)
        return 2

    strict = not args.skip_validation
    try:
        songs, issues = parse_directory(songs_dir, strict=strict)
    except ValidationError as e:
        for issue in e.issues:
            print(issue.format(), file=sys.stderr)
        print(
            f"\nbuild aborted: {len(e.issues)} validation issue(s) "
            f"(use --skip-validation to bypass for local iteration)",
            file=sys.stderr,
        )
        return 1
    if issues:
        # Only reachable when --skip-validation is set; surface but proceed.
        print(
            f"warning: {len(issues)} validation issue(s) — proceeding "
            "because --skip-validation is set",
            file=sys.stderr,
        )

    try:
        config = load_config(config_path)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    selected_names = args.songbook or [b.name for b in config.songbooks]
    try:
        books = [config.find(n) for n in selected_names]
    except KeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    # Relative paths in songbooks.yaml (list-selector files, pdf covers)
    # resolve against the directory that holds the config file.
    config_dir = config_path.parent
    rc = 0
    for book in books:
        print(f"building {book.name} ...")
        try:
            outputs = _build_one(
                book, songs, output_root, config_dir, skip_pdf=args.no_pdf,
            )
        except (SelectorError, FileNotFoundError) as e:
            print(f"error building {book.name}: {e}", file=sys.stderr)
            rc = 1
            continue
        print(f"built {book.name}:")
        for path in outputs:
            print(f"  {path}")
    return rc


def _build_one(
    book: SongbookConfig,
    all_songs: list,
    output_root: Path,
    data_dir: Path,
    *,
    skip_pdf: bool = False,
) -> list[Path]:
    """Build one songbook. Returns the list of generated output files.

    `data_dir` is the directory that relative paths in `songbooks.yaml`
    (list-selector files, pdf covers) resolve against. For a split HTML
    songbook only the split `index.html` is listed, not each per-song
    page.
    """
    # Each songbook gets its own song-object copies so transposition and
    # subtitle mutation in one don't leak into the next.
    import copy
    songs_copy = [copy.deepcopy(s) for s in all_songs]
    selected = select_for_songbook(songs_copy, book, root=data_dir)
    for s in selected:
        transpose_song(s)

    output_dir = output_root / book.name
    outputs: list[Path] = []
    if book.html:
        HtmlRenderer(book, selected).write(output_dir)
        copy_assets(output_dir)
        outputs.append(output_dir / f"{book.name}.html")
        if book.split:
            # Split-mode pages live in a subdirectory and reference assets
            # via the same relative paths as the top-level pages, so the
            # subdirectory needs its own copy.
            split_dir = output_dir / f"{book.name}_split"
            copy_assets(split_dir)
            outputs.append(split_dir / "index.html")

    if book.pdf.enabled and not skip_pdf:
        pdf_path = PdfRenderer(book, selected).write(output_dir, root=data_dir)
        outputs.append(pdf_path)

    return outputs


def _selector_desc(sel) -> str:
    """Compact one-line description of a selector for `list` output."""
    from .config import (
        ArtistSelector,
        ListSelector,
        RegexSelector,
        TagSelector,
        YearRangeSelector,
    )
    if isinstance(sel, RegexSelector):
        return f"regex {sel.pattern!r}"
    if isinstance(sel, TagSelector):
        return f"tag {sel.value}"
    if isinstance(sel, ArtistSelector):
        return f"artist {sel.value}"
    if isinstance(sel, YearRangeSelector):
        return f"year_range {sel.start}-{sel.end}"
    if isinstance(sel, ListSelector):
        return f"list {sel.file}"
    return "<unknown>"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="songbook_builder")
    p.add_argument(
        "--data-dir",
        help="path to the songbook data directory (holds songs/, songbooks/, "
        "songbooks.yaml). Overrides SONGBOOK_DATA_DIR and songbook.local.yaml.",
    )
    p.add_argument("--config", help="override the songbooks.yaml location")
    sub = p.add_subparsers(dest="cmd", required=True)

    pv = sub.add_parser("validate", help="parse every song and report any issues")
    pv.add_argument("--songs-dir", help="override the songs directory location")
    pv.set_defaults(func=cmd_validate)

    pls = sub.add_parser("list", help="list configured songbooks")
    pls.set_defaults(func=cmd_list)

    pl = sub.add_parser("list-songs", help="list songs (optionally filtered to one songbook)")
    pl.add_argument("--songs-dir", help="override the songs directory location")
    pl.add_argument("--songbook", help="only list songs that belong to this songbook")
    pl.set_defaults(func=cmd_list_songs)

    pb = sub.add_parser("build", help="build the configured songbook outputs")
    pb.add_argument("--songs-dir", help="override the songs directory location")
    pb.add_argument("--output-dir", help="override the output directory location")
    pb.add_argument(
        "--songbook", action="append",
        help="build only this songbook (repeat for several); default is all",
    )
    pb.add_argument(
        "--skip-validation", action="store_true",
        help="skip strict parse validation (LOCAL DEV ONLY -- do not use in CI)",
    )
    pb.add_argument(
        "--no-pdf", action="store_true",
        help="skip PDF generation even for songbooks with pdf.enabled=true",
    )
    pb.set_defaults(func=cmd_build)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
