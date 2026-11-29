"""A farm: several agents on one host, published through a Cloudflare Tunnel behind Cloudflare Access.

A farm file (YAML) names the agents, the domain and who may sign in. ``render``
writes one directory with everything the host needs:

    compose.yaml            the agents, the portal, cloudflared (and Ollama, if asked)
    .env.example            tokens and credentials, by name only
    agents/<name>/          each agent's deployment.json, for smoke and the registry
    cloudflare/             Terraform root: tunnel, DNS, Access (module copied in)
    systemd/                timer that re-checks the agents and refreshes the portal
    farm.json               what ``check`` needs

No port is published beyond 127.0.0.1. Callers come in through the tunnel, and
every hostname is an Access application: cloudflared refuses requests that do
not carry its Access token. The agents still require their own bearer tokens.
"""

from .check import check
from .compose import compose
from .config import FORMAT, load
from .render import render

__all__ = ["FORMAT", "check", "compose", "load", "render"]
