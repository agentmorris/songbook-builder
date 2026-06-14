# Songbook Builder

This repository holds the Python tool that builds an online songbook (the content behind awesomesongbook.com). Each song is a plain-text chordpro file; the build tool reads those files, selects and orders them into one or more *songbooks*, transposes each song to its preferred key, and renders HTML and PDF output.

The song files and songbook definitions are *content*, not code. They live in a separate **data directory** — typically a private repository, since the song files are copyrighted — that you point the tool at (see "The songbook data directory"). This repository contains only the build tool and its page assets; it ships with no songs.

## Build command reminder

If I'm visiting this repo, I'm probably looking for this:

```bash
cd c:\git\songbook-builder\python && mamba activate songbook && python -m songbook_builder build
```

This assumes the data directory has already been configured — a one-time step described below.

## High-level overview

The pipeline reads two things from the data directory:

- `songs/` — one `.txt` file per song, in a simple chordpro-style format.
- `songbooks.yaml` — defines each songbook: which songs it contains, how they're ordered, and what output to produce.

From these, the build tool produces, per songbook:

- A single-page HTML file containing a table of contents and every song.
- Optionally, a `_split/` directory with one HTML file per song plus an `index.html` table of contents.
- Optionally, a book-style PDF.

Every transformation happens at generation time from a parsed in-memory model of each song. The tool parses each chordpro file once into a structured form, and the HTML and PDF renderers consume that structure directly.

The tool runs anywhere Python runs; it has no platform-specific dependencies.

## The songbook data directory

This repository is the build tool only; it ships with no song content. The songs, set-lists, songbook definitions, and any PDF covers live in a separate data directory. You tell the tool where that directory is in one of three ways, checked in this order:

- `songbook.local.yaml` at the root of this repo — a small, gitignored file holding a single `data_dir` key:

  ```yaml
  data_dir: C:/path/to/songbook-data
  ```

- the `SONGBOOK_DATA_DIR` environment variable.

- the `--data-dir PATH` command-line flag, which overrides both of the above.

If none is set, every command fails immediately with a message explaining how to configure it.

The data directory is expected to contain:

```
<data-dir>/
├── songs/             Chordpro source files, one per song ("Artist - Title.txt")
├── songbooks/         Set-list text files for the "list" selector
├── songbooks.yaml     Songbook definitions (see "Songbook configuration")
├── *.pdf              Any PDF covers referenced by songbooks.yaml (optional)
└── output/            Build output, written here by default (gitignored)
```

Paths written inside `songbooks.yaml` — `list`-selector files and PDF covers — are resolved relative to the directory that holds `songbooks.yaml` (the data directory). Build output is written to `<data-dir>/output/` unless overridden with `--output-dir`.

## Repository layout

```
.
├── python/                     The build tool
│   ├── songbook_builder/       Importable package
│   │   ├── parser.py           Chordpro .txt -> Song model
│   │   ├── model.py            Song / Section / Line / Chunk dataclasses
│   │   ├── transpose.py        Key arithmetic and chord rewriting
│   │   ├── selector.py         The five songbook source types
│   │   ├── config.py           Loads and validates songbooks.yaml
│   │   ├── html_render.py      HTML output
│   │   ├── pdf_render.py       PDF output
│   │   ├── render_view.py      Shared model-to-view conversion
│   │   ├── assets.py           Copies CSS/JS/images into the output
│   │   ├── cli.py              Command-line entry point
│   │   ├── templates/          Jinja HTML template
│   │   └── static/             Page assets copied into every build:
│   │       ├── songbook.css    stylesheet
│   │       ├── transposer.js   transpose buttons + page chrome
│   │       ├── scrolling.js    auto-scroll engine
│   │       ├── jquery-1.12.0.min.js
│   │       └── images/         toolbar button PNGs, transpose arrows, etc.
│   ├── tests/                  pytest suite
│   └── pyproject.toml
├── requirements.txt            Python dependencies
├── README.md
├── songbook.local.yaml         Local pointer to the data directory (you create this; gitignored)
└── scratch/                    Scratch space for temporary files (gitignored)
```

Build output goes to the data directory (`<data-dir>/output/`), not this repo; it is regenerated on every run and is not checked in. To publish, its contents are uploaded under the corresponding URL on the hosting server.

### Temporary files

Do not place temporary or scratch files (screenshots, intermediate dumps, ad-hoc test output) in the repo root. The repo root is under source control and a polluted working tree makes `git status` noisy. Use `scratch/` instead — it's gitignored and intended exactly for this kind of throwaway content.

## Input format: chordpro `.txt` files

Every file in the data directory's `songs/` folder is one song. The filename must be `Artist - Title.txt` — the artist and title are split on the first ` - `.

A song file has two parts: a block of tags, then the body (lyrics with inline chords).

### Tags

A tag is written `{name:value}` or, for flags, `{name}`. The supported tags are:

Key/value tags:

- `{title:...}` — must equal `Artist - Title` from the filename (a trailing `?` is ignored in the comparison).
- `{artist:...}` — must equal the artist from the filename.
- `{key:...}` — the key the song is written in (e.g. `D`, `Am`, `Bb`).
- `{preferred_key:...}` — the key the song should be rendered in. The tool transposes from `key` to `preferred_key`.
- `{year:...}` — the song's year, an integer.
- `{cover_artist:Artist:Year}` — marks the song as a cover; used by artist and year-range songbooks.
- `{soundtrack:...}` — the film/TV show the song appears in.
- `{c:...}` — a comment. Renders as an italic prose line in its place in the body. An empty `{c:}` renders as a blank line (stanza break).
- `{transcription_version:...}`, `{online_version:...}`, `{note:...}`, `{arrangement:...}`, `{define:...}`, `{x:...}` — informational; carried in the model but not specially rendered.

Flag tags:

- `{soc}` / `{eoc}` — start / end of a chorus block.
- `{sot}` / `{eot}` — start / end of a tab block.
- `{no_chorus}` — declares that the song deliberately has no chorus.

### Lyrics and chords

In the body, chords are written inline in square brackets, immediately before the syllable they sit over:

```
[D]I've been [A/D]cheated by [D]you since I don't know [G]when
```

The renderer places each chord above the lyric text that follows it.

A line made up only of chords (no lyric text) is a chord-only line — for example a chord progression or an intro. Chord-only lines may include transition markers like `-->` (rendered as an arrow). They flow as a horizontal sequence rather than stacking chords above empty space.

### The space-after-chord rule

A single space between a chord's closing bracket and the next word is meaningful. It says the chord sits *before* the next word rather than directly *above* it:

```
[D]You want a love       chord D sits directly above "You"
[D] You want a love      chord D sits to the left of "You"
```

This is the only place whitespace is significant. Everywhere else, runs of whitespace are collapsed to a single space, and trailing whitespace is ignored. Two or more consecutive spaces are treated as a typo and collapsed.

### Choruses, tabs, comments

A chorus is the lines between `{soc}` and `{eoc}`; the renderer marks it (a left bar or a tinted box, depending on output). A tab block is the lines between `{sot}` and `{eot}`, rendered verbatim in a monospaced font. A `{c:...}` comment renders as an italic line.

A blank line in the source is a stanza break and is preserved in the output.

### Validation

Parsing is strict. Any of the following is a build-failing error: a lower-case chord, mismatched brackets, an unknown tag, a missing or duplicated `key`/`title`/`artist`, a title or artist that disagrees with the filename, a song with neither a chorus nor `{no_chorus}`, an unbalanced `{soc}`/`{eoc}` or `{sot}`/`{eot}`, a lyric line that starts lower-case or ends with stray punctuation, and similar issues.

A song that fails validation aborts the whole build. Run `validate` (see "Building") to check the whole corpus at once. The `--skip-validation` flag disables these checks for local iteration only; it must never be used in an automated build.

## Songbook configuration: `songbooks.yaml`

`songbooks.yaml` at the root of the data directory defines every songbook. It has a single top-level key, `songbooks`, holding a list of entries:

```yaml
songbooks:
  - name: dan_songbook
    title: Dan&rsquo;s Big Awesome Acoustic Songbook
    selector:
      type: regex
      pattern: '.'
    split: true
    html: true
    pdf:
      enabled: true
      cover: "Dan's Big Awesome Acoustic Songbook Cover.pdf"
      toc: true
      odd_page_starts: true
```

Each entry's fields:

- `name` — used as the output folder name (`output/<name>/`) and the prefix for output files. Required.
- `title` — the songbook's display title. May contain HTML entities. Required.
- `selector` — which songs to include, and how (see below). Required.
- `subtitle` — optional; a per-song subtitle source (see below).
- `split` — if true, also produce a `_split/` directory with one page per song. Default false.
- `html` — if true, produce HTML output. Default true.
- `pdf` — PDF options (see below).

### Selectors

The `selector` block has a `type` and type-specific fields. The five types:

- `regex` — include a song if its filename matches a regular expression.

  ```yaml
  selector:
    type: regex
    pattern: '.'          # '.' matches every song
  ```

- `tag` — include a song if it has the named tag (any value).

  ```yaml
  selector:
    type: tag
    value: soundtrack
  ```

- `artist` — include a song if its `{artist}` matches, ignoring case, whitespace, commas, and ampersands.

  ```yaml
  selector:
    type: artist
    value: Billy Joel
  ```

- `year_range` — include a song if its `{year}` is within `[start, end]` inclusive.

  ```yaml
  selector:
    type: year_range
    start: 1966
    end: 1975
  ```

- `list` — include the songs named in an external set-list file, in that file's order.

  ```yaml
  selector:
    type: list
    file: songbooks/rewind.txt
  ```

For `artist` and `year_range` songbooks, a second pass appends any song whose `{cover_artist:Artist:Year}` matches the same artist or year range. These appended songs get the subtitle `cover`.

### Subtitles

The optional `subtitle` block gives each song a small parenthetical subtitle (shown in the table of contents and next to the song title). It reads a tag's value, falling back to a second tag if the first is absent:

```yaml
subtitle:
  tag: year
  fallback_tag: cover_artist
```

### PDF options

The `pdf` block:

- `enabled` — produce a PDF for this songbook. Default true.
- `cover` — path (relative to the data directory) to a PDF prepended as the cover. Optional.
- `toc` — include a table of contents in the PDF. Default false.
- `odd_page_starts` — force multi-page songs to begin on a left-hand page. Default false.
- `page_size` — `letter` or `a4`. Default `letter`.

When `enabled` is false the whole PDF pipeline is skipped for that songbook.

## Set-list files

A `list`-type songbook draws its songs from a text file under the data directory's `songbooks/` folder. The file has one song title per line — matched exactly against the `{title}` tag — in the order they should appear. Blank lines and lines beginning with `#` are ignored. If a listed title isn't found in the corpus, the build fails.

## Transposition

Each song is transposed from its `{key}` to its `{preferred_key}` before rendering. Chord roots and slash-chord bass notes are shifted by the interval between the two keys; chord qualities and extensions (`m`, `maj7`, `sus4`, `add9`, ...) are preserved. The spelling of the result — sharps versus flats — follows the target key: a song rendered in a sharp key uses sharps, one in a flat key uses flats.

In the browser, the transpose buttons next to each song title (and the `keychange` URL parameter) re-transpose the song live.

## Building

The tool is the `songbook_builder` package under `python/`. Run all commands from the `python/` directory.

### Setup

Install the dependencies once:

```
pip install -r ../requirements.txt
```

Then point the tool at your data directory by creating `songbook.local.yaml` at the repo root (see "The songbook data directory"). This is a one-time step per checkout.

### Commands

```
python -m songbook_builder validate
        Parse every song and report validation issues. Builds nothing.

python -m songbook_builder list
        List the songbooks defined in songbooks.yaml.

python -m songbook_builder list-songs [--songbook NAME]
        List songs — all of them, or just those selected for one songbook.

python -m songbook_builder build [--songbook NAME ...] [--no-pdf] [--skip-validation]
        Build songbooks. With no --songbook, builds every songbook in
        songbooks.yaml; pass --songbook (repeatable) to build a subset.
        --no-pdf skips PDF generation. --skip-validation disables strict
        parse checks (local use only).
```

Common options: `--data-dir PATH` sets the data directory for this run, overriding `songbook.local.yaml` and `SONGBOOK_DATA_DIR`. The other locations default to that directory but can be set individually: `--config PATH` for `songbooks.yaml`, `--songs-dir PATH` for `songs/`, and `--output-dir PATH` for the output location.

To build everything, run the following from the `python` folder:

```
python -m songbook_builder build
```

The command exits non-zero on any validation error or build failure.

## Output

Each songbook is written to `<data-dir>/output/<name>/` (override the location with `--output-dir`):

```
output/<name>/
├── <name>.html             Single-page HTML: table of contents + every song
├── <name>.pdf              Book-style PDF (if pdf.enabled)
├── <name>_split/           Per-song HTML (if split: true)
│   ├── index.html          Table of contents linking to each song page
│   └── s_<song-id>.html    One file per song
├── songbook.css
├── transposer.js
├── scrolling.js
├── jquery-1.12.0.min.js
└── images/
```

Per-song HTML files and anchors use a stable id derived from the artist and title (lower-cased, non-alphanumeric characters removed, prefixed with `s_`), so links to individual songs stay valid across rebuilds.

## Browser features

The generated HTML pages include:

- Live transposition — up/down buttons by each song title.
- An auto-scroll toolbar (play/pause, faster/slower, home, random song, guitar challenge), also driven by keyboard: space toggles scrolling, arrow keys change speed, `r` jumps to a random song, `h` goes home, `c` shows a guitar challenge.

Long lines do not wrap; the reader pans or zooms. Keeping lines a reasonable length is the responsibility of the song file's author.
