"""Command line: ``agent-pipeline run | status`` (ADR 0015 decision 9).

Exit codes: 0 done, 1 a stage failed, 2 wrong use or an input error (including a ledger
signature that does not verify), 3 waiting for a person, 4 the budget ran out.
"""

from __future__ import annotations

import argparse
import sys

from agent_spec.ledger import LedgerError

from .runner import EXIT_USAGE, run
from .signing import SignatureError
from .status import status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-pipeline", description="Run a declared pipeline and keep its signed run ledger.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="run the pipeline's stages in order until one fails or waits for a person")
    p.add_argument("pipeline", help="pipeline file (kind: Pipeline)")
    p.add_argument("--run-dir", required=True, help="the run's directory; holds ledger.json and its signature")
    p.add_argument("--signing-key", required=True,
                   help="the pipeline's Ed25519 private key (agent-factory keygen); must be outside any repository")

    p = sub.add_parser("status", help="print the run's ledger after verifying its signature")
    p.add_argument("run_dir", help="the run's directory")
    p.add_argument("--public-key", help="verify against this public key (default: ledger.pub in the run directory)")
    p.add_argument("--json", action="store_true", help="print the verified ledger as JSON")

    args = parser.parse_args(argv)
    if args.command == "run":
        result = run(args.pipeline, args.run_dir, args.signing_key)
        stream = sys.stderr if result.code == EXIT_USAGE else sys.stdout
        print("\n".join(result.lines), file=stream)
        return result.code
    try:
        print(status(args.run_dir, args.public_key, args.json))
    except (SignatureError, LedgerError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    return 0


if __name__ == "__main__":
    sys.exit(main())
