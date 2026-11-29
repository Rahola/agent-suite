"""docs/studio-build-and-define.md works as written: its own shell steps, run in a temporary installation, give a
studio whose Build and Define are configured (issue #59 follow-up). No model is called."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from agent_factory import keygen, keyid, load_private_key
from agent_pipeline import load_pipeline_file
from agent_studio.config import load_config

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "studio-build-and-define.md"


def guide_steps() -> list[str]:
    """The bash blocks of the guide, in order: the variables, then steps 1 to 4."""
    return re.findall(r"```bash\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)


def test_the_guide_s_steps_give_a_configured_studio(tmp_path):
    install = tmp_path / "runtime"
    for name in ("pipeline", "approver"):
        keygen(install / "keys" / name)
    blocks = guide_steps()
    variables, steps = blocks[0], blocks[1:5]  # step 6 needs a real farm, so it is not run here
    script = "\n".join([
        "set -euo pipefail",
        "sudo() { \"$@\"; }  # the steps use sudo because farm/studio belongs to uid 10001",
        variables,
        f"R={install}; F=$R/farm/studio; SRC={ROOT}; NAME='Test Approver'; EMAIL=tester@example.com",
        *steps,
    ])
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr

    studio = install / "farm" / "studio"
    (studio / "studio.yaml").write_text((install / "studio.yaml").read_text())  # what install.sh copies in step 6
    config = load_config(studio / "studio.yaml")
    user = config.user("tester@example.com")
    assert set(user.may) == {"build", "approve", "calls", "define"} and user.approver == "Test Approver"
    assert config.path(config.pipeline_public_key).is_file() and config.path(config.define.providers).is_file()
    for p in config.pipelines:
        assert config.path(p.file).is_file() and config.path(p.risk).is_file()

    pipeline_file = config.path(config.pipelines[0].file)
    pipeline = load_pipeline_file(pipeline_file)
    (listed,) = pipeline.approvers
    assert listed.name == user.approver  # the studio signs as a name the pipeline lists
    approver_key = load_private_key(studio / "keys" / "approver.key")
    listed_public = pipeline_file.parent / listed.public_key
    assert listed_public.read_bytes() == (install / "keys" / "approver" / "signing.pub").read_bytes()
    assert keyid(approver_key.public_key()) == keyid(load_private_key(install / "keys" / "approver" / "signing.key").public_key())
    for private in ("pipeline.key", "approver.key"):
        assert oct((studio / "keys" / private).stat().st_mode & 0o777) == "0o600"
    assert "mistral-small-latest" in (studio / "providers.yaml").read_text()
