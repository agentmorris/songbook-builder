"""Validation errors raised by the parser and other strict-mode checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ValidationIssue:
    """One problem detected in a single song file.

    `line_no` is 1-based when known, or None when the issue applies to the
    whole file. `line_text` is the raw source line that triggered the issue
    (also optional) — included verbatim so error messages match what the
    operator sees in their editor.
    """

    path: Path
    code: str
    message: str
    line_no: int | None = None
    line_text: str | None = None

    def format(self) -> str:
        loc = f"{self.path.name}"
        if self.line_no is not None:
            loc += f":{self.line_no}"
        out = f"[{self.code}] {loc}: {self.message}"
        if self.line_text is not None:
            out += f"\n    {self.line_text.rstrip()}"
        return out


class ValidationError(Exception):
    """Raised when one or more songs fail strict validation.

    Holds the full list of issues so callers can print all of them rather
    than failing on the first.
    """

    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        if len(issues) == 1:
            summary = issues[0].format()
        else:
            summary = (
                f"{len(issues)} validation issue(s):\n"
                + "\n".join(i.format() for i in issues)
            )
        super().__init__(summary)
