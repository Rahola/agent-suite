"""The licence is stated once and every package carries it (Apache-2.0)."""

from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = sorted(p.parent for p in (ROOT / "packages").glob("*/pyproject.toml"))
APACHE_2_0_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"  # apache.org/licenses/LICENSE-2.0.txt


def test_the_licence_text_is_the_unmodified_apache_2_0():
    assert hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest() == APACHE_2_0_SHA256


def test_the_notice_and_the_policies_exist_and_are_linked_from_the_readme():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ("NOTICE", "SECURITY.md", "CONTRIBUTING.md"):
        assert (ROOT / name).is_file() and name in readme, name
    assert "Apache License, Version 2.0" in (ROOT / "NOTICE").read_text(encoding="utf-8")


@pytest.mark.parametrize("package", PACKAGES, ids=lambda p: p.name)
def test_every_package_declares_the_licence_and_ships_the_text(package):
    project = tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["license"] == "Apache-2.0" and project["project"]["license-files"] == ["LICENSE"]
    assert project["build-system"]["requires"] == ["hatchling>=1.27"]  # SPDX license expressions need it
    link = package / "LICENSE"
    assert link.is_symlink() and link.resolve() == (ROOT / "LICENSE").resolve()  # one text, no copies to drift
