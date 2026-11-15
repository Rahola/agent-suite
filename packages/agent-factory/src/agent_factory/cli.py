"""Command line: ``agent-factory catalog | build | verify | image | runtime-dockerfile | deploy | smoke``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from agent_spec import catalog_from_tools, load_manifest, verify_bundle

from .build import DEFAULT_ADAPTER, FactoryError, build_bundle, describe, load_adapter
from .deploy import TARGETS, describe_deployment, smoke, write_deployment
from .image import default_tag, docker_build, image_ref, runtime_dockerfile, write_image_context


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-factory")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build", help="stage 1: check and test a spec, then write an agent bundle")
    p.add_argument("spec")
    p.add_argument("--out", required=True, help="bundle directory to write")
    p.add_argument("--policy", help="organisation policy file")
    p.add_argument("--catalog", help="tool catalog file")
    p.add_argument("--tasks", help="acceptance tasks file to carry in the bundle")
    p.add_argument("--tools", help="'module:function' returning the agent's tools (default: the runtime's)")
    p.add_argument("--mcp", help="tools config file listing the MCP servers that provide the agent's tools")
    p.add_argument("--adapter", default=DEFAULT_ADAPTER, help="runtime adapter module")
    p.add_argument("--version", default="0.1.0")
    p.add_argument("--force", action="store_true", help="replace an existing bundle directory")

    p = sub.add_parser("catalog", help="write a tool catalog from the tools MCP servers or a Python module offer")
    p.add_argument("--mcp", help="tools config file listing MCP servers")
    p.add_argument("--tools", help="'module:function' returning tools")
    p.add_argument("--name", default="tools", help="catalog name")
    p.add_argument("--owner", default="")
    p.add_argument("--adapter", default=DEFAULT_ADAPTER)
    p.add_argument("--out", help="write to this file instead of stdout")

    p = sub.add_parser("verify", help="check that a bundle is intact and passed its gate")
    p.add_argument("bundle")

    p = sub.add_parser("image", help="stage 2: write a container build context for a bundle")
    p.add_argument("bundle")
    p.add_argument("--out", required=True, help="build context directory to write")
    p.add_argument("--runtime-image", default="agentsuite-runtime:0.1.0", help="shared runtime base image")
    p.add_argument("--tag", help="image tag (default: <name>:<version>)")
    p.add_argument("--build", action="store_true", help="also run docker build")

    p = sub.add_parser("runtime-dockerfile", help="print the Dockerfile of the shared runtime image")
    p.add_argument("--adapter", default=DEFAULT_ADAPTER)

    p = sub.add_parser("deploy", help="stage 3: write the files that put an agent image into service on a target")
    p.add_argument("bundle")
    p.add_argument("--target", required=True, choices=sorted(TARGETS))
    p.add_argument("--out", required=True, help="directory for the deployment files")
    p.add_argument("--model", required=True, help="'profile:model' the agent will use, or a profile name")
    p.add_argument("--image", help="image to run (default: <name>:<version>)")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--bind", default="127.0.0.1", help="host address to publish on (default: this machine only)")
    p.add_argument("--pass-env", action="append", default=[], metavar="NAME",
                   help="environment variable holding a credential to pass to the agent; repeatable")
    p.add_argument("--no-token", action="store_true", help="do not require a bearer token from callers")

    p = sub.add_parser("smoke", help="check a running agent against its deployment: right bundle, right model, not in test mode")
    p.add_argument("deployment", help="deployment directory or deployment.json")
    p.add_argument("--url", help="where the agent answers (default: http://<bind>:<port> from the deployment)")
    p.add_argument("--token-env", default="AGENT_TOKEN", help="environment variable holding the bearer token")
    p.add_argument("--task", help="also send this task and require a non-empty answer (calls the real model)")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            manifest = build_bundle(args.spec, args.out, args.policy, args.catalog, args.tasks, args.tools, args.mcp,
                                    args.adapter, args.version, args.force)
            print(describe(manifest))
            print(f"wrote:   {args.out}")
            return 0

        if args.command == "catalog":
            if bool(args.mcp) == bool(args.tools):
                raise FactoryError("give exactly one of --mcp or --tools")
            adapter = load_adapter(args.adapter)
            ref, base = (f"mcp:{Path(args.mcp).name}", Path(args.mcp).parent) if args.mcp else (args.tools, Path("."))
            try:
                tools = adapter.load_registry(ref, base).all()
            except Exception as exc:
                raise FactoryError(f"cannot load the tools: {exc}") from exc
            text = yaml.safe_dump(catalog_from_tools(args.name, tools, args.owner).model_dump(), sort_keys=False, allow_unicode=True)
            if args.out:
                Path(args.out).parent.mkdir(parents=True, exist_ok=True)
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"wrote {args.out}: {len(tools)} tool(s)")
            else:
                print(text, end="")
            return 0

        if args.command == "verify":
            problems = verify_bundle(args.bundle)
            if problems:
                print("\n".join(f"FAIL {p}" for p in problems))
                return 1
            print(describe(load_manifest(args.bundle)))
            print("ok: the bundle is intact and passed its gate")
            return 0

        if args.command == "deploy":
            deployment = describe_deployment(args.bundle, args.target, args.model, args.image, args.port, args.bind,
                                             not args.no_token, args.pass_env)
            files = write_deployment(deployment, args.out)
            print(f"wrote {args.out}: {', '.join(files)}")
            print(f"agent:   {deployment.name} {deployment.version} ({deployment.bundle_digest[:19]})")
            print(f"runs:    {deployment.image} with model {deployment.model} on {deployment.bind}:{deployment.port}")
            if deployment.bind not in ("127.0.0.1", "::1"):
                print("warning: published beyond this machine; the agent has no TLS, so put a gateway in front of it")
            if not deployment.require_token:
                print("warning: no token required; anyone who can reach the port can use the agent")
            print(f"next:    cd {args.out} && cp .env.example .env  (fill it in) && docker compose up -d\n"
                  f"         agent-factory smoke {args.out}")
            return 0

        if args.command == "smoke":
            path = Path(args.deployment)
            path = path / "deployment.json" if path.is_dir() else path
            try:
                expected = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise FactoryError(f"cannot read the deployment: {exc}") from exc
            host = "127.0.0.1" if expected["bind"] in ("0.0.0.0", "::") else expected["bind"]
            url = args.url or f"http://{host}:{expected['port']}"
            problems = smoke(url, expected, os.environ.get(args.token_env, ""), args.task)
            if problems:
                print("\n".join(f"FAIL {p}" for p in problems))
                return 1
            print(f"ok: {url} serves {expected['name']} {expected['version']} from the tested bundle, "
                  f"model {expected['model']}, test mode off" + (", smoke task answered" if args.task else ""))
            return 0

        if args.command == "runtime-dockerfile":
            print(runtime_dockerfile(args.adapter), end="")
            return 0

        manifest = write_image_context(args.bundle, args.out, args.runtime_image)
        tag = image_ref(args.tag or default_tag(manifest), "image tag")
        print(f"wrote build context: {args.out}")
        if args.build:
            docker_build(args.out, tag)
            print(f"built image: {tag}")
        else:
            print(f"build it with: docker build -t {tag} {args.out}")
        print(f"test it with:  docker run --rm -p 8080:8080 -e AGENT_TEST_MODE=1 {tag}\n"
              f"               AGENT_URL=http://localhost:8080 agent-suite test {args.out}/bundle/agent.yaml --target http")
        return 0
    except FactoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        for line in exc.details:
            print(f"  {line}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
