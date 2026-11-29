"""infra/terraform/ (ADR 0020, S3): reusable modules with stable state and no agent-suite concepts.

Terraform itself runs in CI (`terraform fmt -check` and `validate` on each module). These checks need no
Terraform: the resource addresses an existing deployment's state holds, the absence of agent-suite names,
and that the package rendering each module ships exactly its files.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

import pytest

INFRA = Path(__file__).resolve().parents[1] / "infra" / "terraform"

# Renaming one of these makes Terraform destroy and recreate it (for the tunnel: a new token). Change this list
# only together with the module README's `terraform state mv` lines.
ADDRESSES = {
    "cloudflare-access-tunnel": {
        "resource.cloudflare_zero_trust_access_policy.allowed",
        "resource.cloudflare_zero_trust_access_application.route",
        "resource.cloudflare_zero_trust_tunnel_cloudflared.farm",
        "resource.cloudflare_zero_trust_tunnel_cloudflared_config.farm",
        "resource.cloudflare_dns_record.route",
        "data.cloudflare_zero_trust_tunnel_cloudflared_token.farm",
    },
    "cloud-run-service": {
        "resource.google_service_account.agent",
        "resource.google_secret_manager_secret_iam_member.agent",
        "resource.google_cloud_run_v2_service.agent",
        "resource.google_cloud_run_v2_service_iam_member.invoker",
    },
}
# Names of this repository's own concepts; a module that uses them is not reusable elsewhere.
FOREIGN = re.compile(r"agent-?suite|agent-factory|agent_factory|AGENT_|bundle|farm", re.IGNORECASE)
BLOCK = re.compile(r'^(resource|data)\s+"([^"]+)"\s+"([^"]+)"', re.MULTILINE)


def tf_files(module: str) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted((INFRA / module).glob("*.tf"))}


def test_every_module_is_listed_and_documented():
    assert sorted(p.name for p in INFRA.iterdir() if p.is_dir()) == sorted(ADDRESSES)
    for module in ADDRESSES:
        assert (INFRA / module / "README.md").is_file(), module


@pytest.mark.parametrize("module", sorted(ADDRESSES))
def test_resource_addresses_stay_the_same(module):
    found = {f"{kind}.{type_}.{name}" for text in tf_files(module).values() for kind, type_, name in BLOCK.findall(text)}
    assert found == ADDRESSES[module]


@pytest.mark.parametrize("module", sorted(ADDRESSES))
def test_the_module_names_no_agent_suite_concept(module):
    """Variables, outputs, values and defaults are what another project sees; only the state addresses keep old names."""
    for name, text in tf_files(module).items():
        text = re.sub(r"(?m)#.*$", "", text)  # the comments explain the kept addresses
        text = BLOCK.sub("", text)
        text = re.sub(r"\b(?:data\.)?(?:cloudflare|google)_\w+\.\w+", "", text)  # references to those addresses
        assert not FOREIGN.findall(text), f"{module}/{name}: {FOREIGN.findall(text)}"


# The package that renders a call to each module ships it: <package>/terraform/<module> links to infra/terraform/<module>.
OWNER = {"cloudflare-access-tunnel": "agent_ops", "cloud-run-service": "agent_factory"}


@pytest.mark.parametrize("module", sorted(ADDRESSES))
def test_the_owning_package_ships_exactly_these_files(module):
    """The link means the wheel and an editable install carry the same files as infra/terraform, with no second copy."""
    assert sorted(OWNER) == sorted(ADDRESSES)
    shipped = resources.files(OWNER[module]).joinpath("terraform", module)
    assert {item.name: item.read_text(encoding="utf-8") for item in shipped.iterdir() if item.name.endswith(".tf")} \
        == tf_files(module)
