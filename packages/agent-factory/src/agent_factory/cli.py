"""Command line: ``agent-factory build | verify | image | runtime-dockerfile``."""

from __future__ import annotations

import argparse
import sys

from agent_spec import load_manifest, verify_bundle

from .build import DEFAULT_ADAPTER, FactoryError, build_bundle, describe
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
    p.add_argument("--adapter", default=DEFAULT_ADAPTER, help="runtime adapter module")
    p.add_argument("--version", default="0.1.0")
    p.add_argument("--force", action="store_true", help="replace an existing bundle directory")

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

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            manifest = build_bundle(args.spec, args.out, args.policy, args.catalog, args.tasks, args.tools,
                                    args.adapter, args.version, args.force)
            print(describe(manifest))
            print(f"wrote:   {args.out}")
            return 0

        if args.command == "verify":
            problems = verify_bundle(args.bundle)
            if problems:
                print("\n".join(f"FAIL {p}" for p in problems))
                return 1
            print(describe(load_manifest(args.bundle)))
            print("ok: the bundle is intact and passed its gate")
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
