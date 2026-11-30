"""Render the printable quick guides in docs/guides/ from their HTML sources to PDF.

    python tools/render_guides.py              # every docs/guides/*.html
    python tools/render_guides.py cli-quick-guide.html

Uses a headless Chrome or Chromium: $CHROME if set, else the first of google-chrome, chromium, chromium-browser
on PATH. The HTML is the source; edit it and render again, and commit both. tests/test_install.py checks that the
guides name only commands and options that exist.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

GUIDES = Path(__file__).resolve().parents[1] / "docs" / "guides"


def chrome() -> str:
    for candidate in (os.environ.get("CHROME"), "google-chrome", "chromium", "chromium-browser"):
        if candidate and (shutil.which(candidate) or Path(candidate).is_file()):
            return shutil.which(candidate) or candidate
    sys.exit("no Chrome or Chromium found: set CHROME to its path")


def render(source: Path) -> Path:
    out = source.with_suffix(".pdf")
    subprocess.run([chrome(), "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={out}", source.resolve().as_uri()], check=True, capture_output=True)
    return out


def main(argv: list[str]) -> int:
    sources = [GUIDES / name for name in argv] if argv else sorted(GUIDES.glob("*.html"))
    for source in sources:
        print(f"wrote {render(source).relative_to(GUIDES.parents[1])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
