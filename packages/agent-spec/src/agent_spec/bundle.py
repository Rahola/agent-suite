"""Agent bundle: what the build stage hands to containerisation.

A bundle is a directory holding the spec, the policy and catalog it was
checked against, its acceptance tasks, the gate report, and a manifest with a
hash of every file. It knows nothing about containers or platforms.

The manifest is what makes "the thing that was tested is the thing that runs"
checkable: every later stage verifies it before using the bundle.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

MANIFEST = "bundle.json"
from .formats import BUNDLE_FORMAT as BUNDLE_VERSION  # noqa: E402


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _files(directory: Path) -> dict[str, str]:
    return {
        str(p.relative_to(directory).as_posix()): file_sha256(p)
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p.name != MANIFEST
    }


def _digest(files: dict[str, str], meta: dict[str, Any]) -> str:
    payload = json.dumps({"files": files, "meta": meta}, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def write_manifest(directory: str | Path, meta: dict[str, Any]) -> dict[str, Any]:
    """Hash every file in the directory and write the manifest. Same input, same digest."""
    directory = Path(directory)
    files = _files(directory)
    manifest = {"format": BUNDLE_VERSION, **meta, "files": files, "digest": _digest(files, meta)}
    (directory / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def load_manifest(directory: str | Path) -> dict[str, Any]:
    path = Path(directory) / MANIFEST
    if not path.is_file():
        raise FileNotFoundError(f"{directory} is not an agent bundle: {MANIFEST} is missing")
    return json.loads(path.read_text(encoding="utf-8"))


def verify_bundle(directory: str | Path) -> list[str]:
    """Problems that make the bundle untrustworthy. An empty list means it is intact and passed its gate."""
    directory = Path(directory)
    try:
        manifest = load_manifest(directory)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        return [str(exc)]
    problems = []
    if manifest.get("format") != BUNDLE_VERSION:
        problems.append(f"unknown bundle format {manifest.get('format')!r}")
    recorded, actual = manifest.get("files", {}), _files(directory)
    for name in sorted(recorded.keys() - actual.keys()):
        problems.append(f"file missing: {name}")
    for name in sorted(actual.keys() - recorded.keys()):
        problems.append(f"file not in manifest: {name}")
    for name in sorted(recorded.keys() & actual.keys()):
        if recorded[name] != actual[name]:
            problems.append(f"file changed after the build: {name}")
    meta = {k: v for k, v in manifest.items() if k not in ("format", "files", "digest")}
    if manifest.get("digest") != _digest(recorded, meta):
        problems.append("manifest digest does not match its contents")
    if not (manifest.get("gate") or {}).get("passed"):
        problems.append("the bundle did not pass its gate")
    spec_hash = recorded.get("agent.yaml", "")
    if (manifest.get("gate") or {}).get("spec_sha256") != spec_hash:
        problems.append("the gate report is for a different spec than the one in the bundle")
    return problems
