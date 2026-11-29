"""The edge interface (ADR 0020, S5c): the checks every edge shares, run against Cloudflare and a second edge.

The second edge, a Caddy reverse proxy behind a forward-auth sign-in service, lives only here. It shows that
the interface does not assume Cloudflare or Terraform: it writes a Caddyfile and runs one container.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from agent_factory import FactoryError
from agent_ops import CLOUDFLARE, IdentityCheck, check_routes, render_edge
from agent_spec import Deployment, Route


class CaddyEdge:
    """A fake second edge: Caddy publishes each route and asks a forward-auth service who the user is."""

    name = "caddy"

    def validate(self, settings: dict[str, Any]) -> list[str]:
        url = str(settings.get("forward_auth", ""))
        return [] if re.match(r"^https?://", url) else ["caddy.forward_auth must be the URL of the sign-in service"]

    def render(self, farm: dict[str, Any], routes: list[Route]) -> dict[str, str]:
        auth = farm["caddy"]["forward_auth"]
        blocks = [f"{r.label}.{farm['domain']} {{\n\tforward_auth {auth} {{\n\t\turi /verify\n\t\tcopy_headers X-Forwarded-User\n"
                  f"\t}}\n\treverse_proxy {r.service.split('://', 1)[1]}\n}}\n" for r in routes]
        return {"caddy/Caddyfile": "\n".join(blocks)}

    def compose_services(self, farm: dict[str, Any], deployments: list[Deployment]) -> dict[str, Any]:
        return {"caddy": {"image": "caddy:2", "volumes": ["./caddy/Caddyfile:/etc/caddy/Caddyfile:ro"],
                          "depends_on": ["portal", *(d.name for d in deployments)]}}

    def env_example(self, farm: dict[str, Any], routes: list[Route]) -> list[str]:
        return []

    def identity(self, settings: dict[str, Any], outputs: dict[str, str]) -> IdentityCheck:
        return IdentityCheck(kind="forward-auth", header="X-Forwarded-User", issuer=settings["forward_auth"], keys_url="",
                             audience="")

    def identity_env(self, farm: dict[str, Any], service: dict[str, Any]) -> dict[str, str]:
        return {service["identity"]["team_env"]: farm["caddy"]["forward_auth"]}

    def identity_env_example(self, farm: dict[str, Any], service: dict[str, Any]) -> list[str]:
        return []


FARM = {
    "name": "home", "domain": "example.dev", "studio": None, "portal": {"hostname": "agents"},
    "images": {"cloudflared": "cloudflare/cloudflared:2026.11.0"},
    "cloudflare": {"account_id": "0" * 32, "zone_id": "f" * 32, "team_name": "example-team", "allow": ["you@example.com"]},
    "caddy": {"forward_auth": "http://auth:9091"},
}
ROUTES = [Route(label="agents", service="http://portal:8080"), Route(label="handbook", service="http://handbook-assistant:8080")]
EDGES = [pytest.param(CLOUDFLARE, id="cloudflare"), pytest.param(CaddyEdge(), id="caddy")]


@pytest.mark.parametrize("edge", EDGES)
def test_every_route_is_published(edge):
    text = "\n".join(render_edge(edge, FARM, ROUTES).values())
    for r in ROUTES:
        assert r.label in text and r.service.split("://", 1)[1] in text, r


@pytest.mark.parametrize("edge", EDGES)
def test_a_route_without_sign_in_is_refused_before_the_edge_renders(edge):
    with pytest.raises(FactoryError, match="every route of a farm needs sign-in") as caught:
        render_edge(edge, FARM, [*ROUTES, Route(label="open", service="http://open:8080", sign_in=False)])
    assert caught.value.details == ["route 'open' has sign_in: false"]


@pytest.mark.parametrize("edge", EDGES)
def test_a_label_used_twice_is_refused(edge):
    with pytest.raises(FactoryError, match="used twice"):
        render_edge(edge, FARM, [*ROUTES, Route(label="agents", service="http://other:8080")])


@pytest.mark.parametrize("edge", EDGES)
def test_the_edge_checks_its_own_settings(edge):
    assert edge.validate({}) and all(isinstance(p, str) for p in edge.validate({}))
    assert edge.validate(FARM[edge.name]) == []


@pytest.mark.parametrize("edge", EDGES)
def test_env_lines_name_variables_only(edge):
    for line in edge.env_example(FARM, ROUTES):
        assert line.startswith("#") or re.match(r"^[A-Z][A-Z0-9_]*=$", line), line


@pytest.mark.parametrize("edge", EDGES)
def test_edge_services_keep_clear_of_the_farm_s_own(edge):
    services = edge.compose_services(FARM, [])
    assert services and not set(services) & {"portal", "studio", "ollama"}


@pytest.mark.parametrize("edge", EDGES)
def test_identity_says_where_the_user_s_token_is(edge):
    check = edge.identity(FARM[edge.name], {"audience": "aud-tag"})
    assert check.header and check.issuer.startswith("http")


SERVICE = {"name": "wiki", "hostname": "wiki", "port": 3000,
           "identity": {"team_env": "WIKI_TEAM", "audience_env": "WIKI_AUD", "origin_env": "WIKI_ORIGIN"}}


@pytest.mark.parametrize("edge", EDGES)
def test_a_service_that_checks_the_user_gets_its_values_under_its_own_names(edge):
    names = set(SERVICE["identity"].values())
    assert set(edge.identity_env(FARM, SERVICE)) <= names
    for line in edge.identity_env_example(FARM, SERVICE):
        assert line.startswith("#") or line.split("=", 1)[0] in names


def test_cloudflare_identity_needs_the_audience_known_only_after_apply():
    with pytest.raises(FactoryError, match="audience tag is not known yet"):
        CLOUDFLARE.identity(FARM["cloudflare"], {})
    check = CLOUDFLARE.identity(FARM["cloudflare"], {"audience": "aud-tag"})
    assert check == IdentityCheck(kind="cloudflare-access", header="Cf-Access-Jwt-Assertion",
                                  issuer="https://example-team.cloudflareaccess.com",
                                  keys_url="https://example-team.cloudflareaccess.com/cdn-cgi/access/certs", audience="aud-tag")


def test_check_routes_accepts_signed_in_unique_routes():
    check_routes(ROUTES)
