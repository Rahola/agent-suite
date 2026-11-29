"""The farm's edge: what publishes its routes, and how the services behind it learn who the user is (ADR 0020).

An ``Edge`` turns the farm's routes into the files that publish them (for Cloudflare, a Terraform root calling
infra/terraform/cloudflare-access-tunnel), the services it runs inside the farm (cloudflared), the lines it needs in
``.env.example``, and an ``IdentityCheck`` for a service that checks the signed-in user itself. The checks every edge
shares are here, in front of any edge: a route without sign-in is refused, and so is a label used twice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

from agent_factory import COMPOSE_LOCKED as LOCKED, FactoryError, hcl, terraform_module
from agent_spec import Deployment, Route

TUNNEL_MODULE = "cloudflare-access-tunnel"
TEAM_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")  # <team> in <team>.cloudflareaccess.com
CF_ID = re.compile(r"^[0-9a-f]{32}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class IdentityCheck:
    """How a service behind the edge checks the signed-in user: a signed token in ``header``, from ``issuer``."""

    kind: str
    header: str
    issuer: str
    keys_url: str
    audience: str


class Edge(Protocol):
    """Publishes a farm's routes. ``name`` is the farm file section holding its settings."""

    name: str

    def validate(self, settings: dict[str, Any]) -> list[str]:
        """Problems with the edge's own settings, as messages for the farm file."""

    def render(self, farm: dict[str, Any], routes: list[Route]) -> dict[str, str]:
        """Files to write, by path in the farm directory: an IaC root, a proxy configuration, ..."""

    def compose_services(self, farm: dict[str, Any], deployments: list[Deployment]) -> dict[str, Any]:
        """Services the edge runs inside the farm's Compose project. None of them publishes a port."""

    def env_example(self, farm: dict[str, Any], routes: list[Route]) -> list[str]:
        """Lines for ``.env.example``, including values that exist only after the edge is applied."""

    def identity(self, settings: dict[str, Any], outputs: dict[str, str]) -> IdentityCheck:
        """The check for a service that verifies the user itself. ``outputs`` holds values known only after apply."""

    def identity_env(self, farm: dict[str, Any], service: dict[str, Any]) -> dict[str, str]:
        """The Compose environment that gives such a service its identity check, under the names it chose."""

    def identity_env_example(self, farm: dict[str, Any], service: dict[str, Any]) -> list[str]:
        """``.env.example`` lines for the values of that check known only after apply."""


def farm_routes(farm: dict[str, Any], deployments: list[Deployment]) -> list[Route]:
    """The portal, the farm's extra services (such as the studio), and every agent, each behind sign-in."""
    routes = [Route(label=farm["portal"]["hostname"], service="http://portal:8080")]
    routes += [Route(label=s["hostname"], service=f"http://{s['name']}:{s['port']}") for s in farm.get("services", [])]
    routes += [Route(label=d.platform["hostname"].split(".", 1)[0], service=f"http://{d.name}:8080") for d in deployments]
    return routes


def check_routes(routes: list[Route]) -> None:
    """What every edge may rely on: each route needs sign-in, and no label is used twice."""
    public = [r.label for r in routes if not r.sign_in]
    if public:
        raise FactoryError("every route of a farm needs sign-in", [f"route {label!r} has sign_in: false" for label in public])
    labels = [r.label for r in routes]
    twice = sorted({label for label in labels if labels.count(label) > 1})
    if twice:
        raise FactoryError("a route label is used twice", [f"route {label!r}" for label in twice])


def render_edge(edge: Edge, farm: dict[str, Any], routes: list[Route]) -> dict[str, str]:
    check_routes(routes)
    return edge.render(farm, routes)


class CloudflareEdge:
    """A Cloudflare Tunnel; every route is an Access application, and cloudflared requires its Access token."""

    name = "cloudflare"

    def validate(self, settings: dict[str, Any]) -> list[str]:
        problems = []
        for key in ("account_id", "zone_id"):
            if not CF_ID.match(str(settings.get(key, ""))):
                problems.append(f"cloudflare.{key} must be the 32-character id from the Cloudflare dashboard")
        if not TEAM_NAME.match(str(settings.get("team_name", ""))):
            problems.append("cloudflare.team_name must be the Zero Trust team name (<team>.cloudflareaccess.com)")
        allow = settings.get("allow")
        if allow is not None and not isinstance(allow, list):
            problems.append(f"allow must be a list, not {allow!r}")
            allow = []
        if not allow:
            problems.append("cloudflare.allow must list at least one e-mail address; nobody else can reach the farm")
        problems += [f"cloudflare.allow: {e!r} is not an e-mail address" for e in allow or [] if not EMAIL.match(str(e))]
        return problems

    def render(self, farm: dict[str, Any], routes: list[Route]) -> dict[str, str]:
        cf = farm["cloudflare"]
        args = {
            "account_id": cf["account_id"], "zone_id": cf["zone_id"], "domain": farm["domain"],
            "team_name": cf["team_name"], "tunnel_name": farm["name"], "routes": {r.label: r.service for r in routes},
            "allowed_emails": list(cf["allow"]),
            "dns_comment": f"agent-factory farm {farm['name']}",  # unchanged since S3: a new comment would update every DNS record
        }
        width = max(len(k) for k in args)
        body = "\n".join(f"  {k.ljust(width)} = {hcl(v)}" for k, v in args.items())
        main = f"""# Generated by agent-ops for the {farm["name"]} farm. Re-render instead of editing.
#
#   export CLOUDFLARE_API_TOKEN=...   # Tunnel: Edit, Access: Apps and Policies: Edit, DNS: Edit
#   terraform init && terraform apply
#   terraform output -raw tunnel_token   # goes to TUNNEL_TOKEN in ../.env
#
# The state holds the tunnel token: keep it out of git and back it up.

terraform {{
  required_providers {{
    cloudflare = {{
      source  = "cloudflare/cloudflare"
      version = "~> 5.0"
    }}
  }}
}}

provider "cloudflare" {{}}

module "tunnel" {{
  source = "./modules/{TUNNEL_MODULE}"

{body}
}}

output "tunnel_token" {{
  value     = module.tunnel.tunnel_token
  sensitive = true
}}

output "urls" {{
  value = module.tunnel.urls
}}
""" + "".join(f"""
output "{s["name"].replace("-", "_")}_aud" {{
  description = "The {s["name"]} service's Access audience tag: {s["identity"]["audience_env"]} in ../.env"
  value       = module.tunnel.aud_tags[{hcl(s["hostname"])}]
}}
""" for s in farm.get("services", []) if s["identity"])
        files = {"cloudflare/main.tf": main, "cloudflare/.gitignore": ".terraform/\n*.tfstate\n*.tfstate.*\n"}
        for name, text in terraform_module(TUNNEL_MODULE, package="agent_ops").items():
            files[f"cloudflare/modules/{TUNNEL_MODULE}/{name}"] = text
        return files

    def compose_services(self, farm: dict[str, Any], deployments: list[Deployment]) -> dict[str, Any]:
        return {"cloudflared": {
            "image": farm["images"]["cloudflared"], **LOCKED,
            "command": ["tunnel", "--no-autoupdate", "run"],
            "environment": {"TUNNEL_TOKEN": "${TUNNEL_TOKEN:?set TUNNEL_TOKEN in .env (terraform -chdir=cloudflare output -raw tunnel_token)}"},
            "depends_on": ["portal", *(s["name"] for s in farm.get("services", [])), *(d.name for d in deployments)],
        }}

    def env_example(self, farm: dict[str, Any], routes: list[Route]) -> list[str]:
        return ["# From: terraform -chdir=cloudflare output -raw tunnel_token", "TUNNEL_TOKEN="]

    def identity(self, settings: dict[str, Any], outputs: dict[str, str]) -> IdentityCheck:
        audience = outputs.get("audience", "")
        if not audience:  # an Access application's audience tag exists only after terraform apply (aud_tags output)
            raise FactoryError("the Access audience tag is not known yet: apply cloudflare/ and read its aud_tags output")
        issuer = f"https://{settings['team_name']}.cloudflareaccess.com"
        return IdentityCheck(kind="cloudflare-access", header="Cf-Access-Jwt-Assertion", issuer=issuer,
                             keys_url=f"{issuer}/cdn-cgi/access/certs", audience=audience)

    def identity_env(self, farm: dict[str, Any], service: dict[str, Any]) -> dict[str, str]:
        names, output = service["identity"], f"{service['name'].replace('-', '_')}_aud"
        aud = names["audience_env"]
        return {names["team_env"]: farm["cloudflare"]["team_name"],
                aud: f"${{{aud}:?set {aud} in .env (terraform -chdir=cloudflare output -raw {output})}}",
                names["origin_env"]: f"https://{service['hostname']}.{farm['domain']}"}

    def identity_env_example(self, farm: dict[str, Any], service: dict[str, Any]) -> list[str]:
        output = f"{service['name'].replace('-', '_')}_aud"
        return [f"# The {service['name']} service's Access audience tag, from: terraform -chdir=cloudflare output -raw {output}",
                f"{service['identity']['audience_env']}="]


CLOUDFLARE = CloudflareEdge()
