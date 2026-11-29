"""Command line: ``agent-studio serve | dockerfile`` (ADR 0019)."""

from __future__ import annotations

import argparse
import os
import sys

from .access import AccessVerifier
from .agents import Farm
from .app import Studio, serve
from .build import Builds
from .config import load_config
from .define import Workspace

DOCKERFILE = """\
FROM python:3.12-slim
# The repository layout is kept under /src: agent_factory/terraform links to infra/terraform (ADR 0020).
COPY packages/agent-spec /src/packages/agent-spec
COPY packages/agent-providers /src/packages/agent-providers
COPY packages/agent-runtime /src/packages/agent-runtime
COPY packages/agent-testsuite /src/packages/agent-testsuite
COPY packages/agent-factory /src/packages/agent-factory
COPY packages/agent-pipeline /src/packages/agent-pipeline
COPY packages/agent-ops /src/packages/agent-ops
COPY packages/agent-studio /src/packages/agent-studio
COPY infra /src/infra
COPY skills /studio-skills
# Behind a TLS-inspecting proxy, pass its CA as a build secret; it is not stored in the image:
#   docker build --secret id=pip_ca,src=/path/to/ca.crt ...
RUN --mount=type=secret,id=pip_ca,required=false \\
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi \\
    && cd /src/packages \\
    && pip install --no-cache-dir ./agent-spec ./agent-providers ./agent-runtime ./agent-testsuite \\
       "./agent-factory[sign]" ./agent-pipeline ./agent-ops ./agent-studio \\
    && cd / \\
    && rm -rf /src \\
    && useradd --uid 10001 --no-create-home studio
USER 10001
EXPOSE 8080
# /studio holds studio.yaml, the workspace, the pipelines and their runs (a volume); keys are mounted read-only.
ENTRYPOINT ["agent-studio", "serve", "--farm", "/farm", "--via", "compose", "--host", "0.0.0.0", "--port", "8080", "--config", "/studio/studio.yaml"]
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-studio", description="A web UI over agent-suite (ADR 0019).")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("serve", help="serve the studio for a rendered farm")
    p.add_argument("--farm", required=True, help="the rendered farm directory (agent-factory farm render)")
    p.add_argument("--via", choices=["compose", "local"], default="local",
                   help="reach the agents by their service names inside the farm (compose) or on 127.0.0.1 ports (local)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--origin", help="the studio's public origin, e.g. https://studio.example.dev (default: $STUDIO_ORIGIN)")
    p.add_argument("--config", help="studio.yaml: who may build, approve and define, and where (default: only Use agent); "
                                    "a path that does not exist is the same as none")
    p.add_argument("--local-user", metavar="EMAIL",
                   help="development only: no Access check, everyone is this user; the server binds to 127.0.0.1")
    sub.add_parser("dockerfile", help="print the Dockerfile of the studio image (build context: the repository root)")
    args = parser.parse_args(argv)

    if args.command == "dockerfile":
        print(DOCKERFILE, end="")
        return 0
    env = dict(os.environ)
    if args.local_user:
        if args.host not in ("127.0.0.1", "::1", "localhost"):
            print("error: --local-user skips sign-in, so the studio only listens on 127.0.0.1", file=sys.stderr)
            return 2
        verifier, origin = None, args.origin or f"http://{args.host}:{args.port}"
    else:
        team, aud = env.get("STUDIO_ACCESS_TEAM", ""), env.get("STUDIO_ACCESS_AUD", "")
        origin = args.origin or env.get("STUDIO_ORIGIN", "")
        missing = [n for n, v in (("STUDIO_ACCESS_TEAM", team), ("STUDIO_ACCESS_AUD", aud), ("STUDIO_ORIGIN or --origin", origin)) if not v]
        if missing:
            print(f"error: set {', '.join(missing)}; or use --local-user for development on 127.0.0.1", file=sys.stderr)
            return 2
        verifier = AccessVerifier(team, aud)
    from pathlib import Path

    try:
        config = load_config(args.config if args.config and Path(args.config).is_file() else None)
    except (ValueError, OSError) as exc:
        print(f"error: {args.config}: {exc}", file=sys.stderr)
        return 2
    configured = args.config is not None and Path(args.config).is_file()
    studio = Studio(Farm(args.farm, env, args.via), origin, verifier=verifier, local_user=args.local_user, config=config,
                    builds=Builds(config, env), workspace=Workspace(config) if configured and config.users else None)
    server = serve(studio, args.host, args.port)
    print(f"agent-studio on {args.host}:{args.port} for {args.farm}, "
          + (f"local user {args.local_user} (no sign-in)" if args.local_user else f"Access team {verifier.team}"), file=sys.stderr)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
