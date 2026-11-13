"""Command line: ``agent-providers list | check``."""

from __future__ import annotations

import argparse
import os
import shutil
import sys

from .check import check
from .config import find_config, load_profiles, resolve
from .errors import ProviderError


def _status(profile) -> str:
    if profile.kind == "cli":
        return "command found" if shutil.which(profile.command[0]) else f"`{profile.command[0]}` not on PATH"
    if profile.kind == "anthropic":
        set_ = [v for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN") if os.environ.get(v)]
        return f"{set_[0]} set" if set_ else "no key in env (an `ant auth login` profile also works)"
    if profile.api_key_env:
        return f"{profile.api_key_env} {'set' if os.environ.get(profile.api_key_env) else 'NOT set'}"
    return f"no key needed ({profile.base_url})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-providers")
    parser.add_argument("--config", help="provider profiles YAML (default: ./providers.yaml or $AGENT_SUITE_PROVIDERS)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show profiles and whether their credentials are in place")
    p = sub.add_parser("check", help="run the live conformance check against one or more models")
    p.add_argument("models", nargs="+", metavar="profile:model")
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            config = find_config(args.config)
            print(f"config: {config or 'built-in profiles only'}\n")
            for name, profile in sorted(load_profiles(args.config).items()):
                tiers = ", ".join(f"{k}={v}" for k, v in profile.tiers.items()) or "-"
                print(f"{name:<14} {profile.access:<13} {profile.kind:<18} tools: {profile.tool_mode:<9} {_status(profile)}")
                print(f"{'':<14} tiers: {tiers}")
            return 0

        failed = False
        for ref in args.models:
            result = check(resolve(ref, config=args.config))
            failed |= not result.ok
            print(f"{result.model}: {'OK' if result.ok else 'FAIL'} ({result.seconds:.1f} s)")
            for step in result.steps:
                print(f"  {'ok  ' if step.ok else 'FAIL'} {step.name:<12} {step.detail}")
        return 1 if failed else 0
    except ProviderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
