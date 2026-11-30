# Quick guides

Printable two-page guides, for people who use agent-suite rather than develop it. Each PDF is rendered from the HTML beside it.

| Guide | For | PDF |
|---|---|---|
| [Studio quick guide](studio-quick-guide.html) | Using the studio in a browser: using agents, deciding held calls, running a pipeline and what its tests check, drafting with Define | [studio-quick-guide.pdf](studio-quick-guide.pdf) |
| [Command line quick guide](cli-quick-guide.html) | Every command, in the order an agent goes through them, with the ones that cost money marked | [cli-quick-guide.pdf](cli-quick-guide.pdf) |

**Changing a guide.** Edit the HTML, then run `python tools/render_guides.py`. It needs a headless Chrome or Chromium: set `$CHROME`, or have `google-chrome` or `chromium` on PATH. Commit both files.

**Keeping them current.** `tests/test_install.py` checks that every command a guide names exists, and that every `--option` it gives a command appears in that command's `--help`. Each guide must still fit on two A4 pages. The fuller references are [the user guide](../user-guide.md), [the studio's Build and Define](../studio-build-and-define.md), and each package's README.
