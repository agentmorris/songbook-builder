"""Copy support assets (CSS, JS, images) into a songbook output dir.

Every asset a built songbook needs ships inside the package, under
`python/songbook_builder/static/`:

  - songbook.css        the stylesheet
  - transposer.js       chord transposition + page chrome
  - scrolling.js        the auto-scroll engine
  - jquery-1.12.0.min.js
  - images/             toolbar button PNGs, transpose arrows, etc.

These are pipeline assets (page chrome), not song data, so they live
with the code rather than in the separate songbook data directory.
"""

from __future__ import annotations

import shutil
from pathlib import Path

# Every CSS/JS file copied verbatim from the package's static dir into
# each output directory.
_STATIC_FILES = (
    "songbook.css",
    "transposer.js",
    "scrolling.js",
    "jquery-1.12.0.min.js",
)


def _static_dir() -> Path:
    return Path(__file__).resolve().parent / "static"


def _images_dir() -> Path:
    return _static_dir() / "images"


def copy_assets(output_dir: Path) -> None:
    """Populate `output_dir` with all static assets a built songbook needs."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # CSS + JS — all shipped inside the package.
    static = _static_dir()
    for name in _STATIC_FILES:
        shutil.copy2(static / name, output_dir / name)

    # images/ — the JS references several files by name (play_25.png,
    # rewind_25.png, etc.), so copy the whole directory.
    images_src = _images_dir()
    images_dst = output_dir / "images"
    if images_src.is_dir():
        if images_dst.exists():
            shutil.rmtree(images_dst)
        shutil.copytree(images_src, images_dst)
