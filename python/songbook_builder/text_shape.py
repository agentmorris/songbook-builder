"""Text-shaping: smart quotes, right-arrow, etc.

The legacy pipeline applied these substitutions as a regex pass over
rendered HTML. The new pipeline applies them at generation time, so
they live close to the model rather than in a post-processing step.

Rules:
  - `-->`  → `→`  (always)
  - `'`    → `‘`  when preceded by whitespace or at start-of-string,
                  else `’`
  - `"`    → alternating `“` / `”` (ldquo, rdquo, ldquo, ...).
            Mismatched-parity strings keep the trailing `"` unchanged.

Chord tokens are NOT shaped — only lyric text and comment text. The
HTML renderer calls `shape_text(...)` on each chunk lyric and on
each comment string; the chord-token strings pass through untouched.
"""

from __future__ import annotations

import re

# Output as Unicode rather than entities — modern HTML handles these
# cleanly and entities are noisy in the source.
LEFT_SINGLE  = "‘"  # ‘
RIGHT_SINGLE = "’"  # ’
LEFT_DOUBLE  = "“"  # “
RIGHT_DOUBLE = "”"  # ”
RIGHT_ARROW  = "→"  # →


def shape_text(s: str) -> str:
    """Apply smart-quote and arrow substitutions to a lyric or comment."""
    s = s.replace("-->", RIGHT_ARROW)
    s = _shape_single_quotes(s)
    s = _shape_double_quotes(s)
    return s


def _shape_single_quotes(s: str) -> str:
    """Convert `'` to left/right single quotes by surrounding context.

    A `'` is a left quote if it's at the start of the string or
    preceded by whitespace; otherwise it's a right quote.
    """
    out: list[str] = []
    for i, ch in enumerate(s):
        if ch != "'":
            out.append(ch)
            continue
        if i == 0 or s[i - 1].isspace():
            out.append(LEFT_SINGLE)
        else:
            out.append(RIGHT_SINGLE)
    return "".join(out)


def _shape_double_quotes(s: str) -> str:
    """Convert `"` to alternating `“` and `”` pairs.

    Pairs are matched by simple position, not by context — first `"`
    becomes left, second becomes right, third left, etc.
    """
    parts: list[str] = []
    seen = 0
    for ch in s:
        if ch == '"':
            parts.append(LEFT_DOUBLE if (seen % 2 == 0) else RIGHT_DOUBLE)
            seen += 1
        else:
            parts.append(ch)
    return "".join(parts)
