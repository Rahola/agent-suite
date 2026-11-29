"""Command line: ``agent-pipeline run | status | approve | confirm-budget`` (ADR 0015 decision 9).

Exit codes: 0 done, 1 a stage failed, 2 wrong use or an input error (including a ledger
signature that does not verify), 3 waiting for a person, 4 the budget ran out.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agent_factory import LedgerSignatureError as SignatureError, verified_ledger
from agent_spec import LedgerError

from . import approvals
from .approvals import ApprovalError
from .runner import EXIT_USAGE, UsageError, load, run
from .signing import check_key_location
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

    p = sub.add_parser("approve", help="sign an approval of the spec or the agent; the next run records it")
    p.add_argument("run_dir", help="the run's directory")
    p.add_argument("--stage", required=True, choices=sorted(approvals.APPROVAL_STAGES),
                   help="spec: after the static checks; agent: after the behaviour tests")
    p.add_argument("--by", required=True, help="your name exactly as listed under approvers in the pipeline file")
    p.add_argument("--key", required=True, help="your Ed25519 private key (agent-factory keygen); must be outside any repository")
    p.add_argument("--note", help="why you approve, or what you checked")
    p.add_argument("--minutes", type=int, help="hands-on minutes you spent since the previous human action (G2)")
    p.add_argument("--pipeline", help="the pipeline file (default: the one the last run used)")

    p = sub.add_parser("confirm-budget", help="sign a confirmation of the pipeline's budget for the next live behaviour run")
    p.add_argument("run_dir", help="the run's directory")
    p.add_argument("--by", required=True, help="your name exactly as listed under approvers in the pipeline file")
    p.add_argument("--key", required=True, help="your Ed25519 private key; must be outside any repository")
    p.add_argument("--limit-eur", required=True, type=float, help="the pipeline's budget.limit_eur, which you confirm")
    p.add_argument("--provider-cap-eur", required=True, type=float, help="the hard spending cap you have set at the provider")
    p.add_argument("--note", help="anything the record should say")
    p.add_argument("--minutes", type=int, help="hands-on minutes you spent since the previous human action (G2)")
    p.add_argument("--pipeline", help="the pipeline file (default: the one the last run used)")

    args = parser.parse_args(argv)
    if args.command in ("approve", "confirm-budget"):
        return _approve(args)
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


def _approve(args) -> int:
    run_dir = Path(args.run_dir)
    try:
        if args.minutes is not None and args.minutes < 0:
            raise ApprovalError("--minutes cannot be negative")
        ledger = verified_ledger(run_dir)
        # Checked with ledger.pub from the run directory: enough to read it, not to trust it. Whatever is signed
        # here takes effect only when the next `run` verifies the ledger with the pipeline's own key.
        print("note: the ledger's signature was checked with ledger.pub from the run directory; "
              "the next `agent-pipeline run` checks it with the pipeline key", file=sys.stderr)
        pipeline_path = Path(args.pipeline) if args.pipeline else approvals.pipeline_pointer(run_dir)
        if pipeline_path is None:
            raise ApprovalError(f"{run_dir} does not say which pipeline it ran; give --pipeline")
        approvals.check_pipeline_digest(ledger, pipeline_path)
        pipeline = load(pipeline_path)
        key = Path(args.key)
        if not key.is_file():
            raise ApprovalError(f"the key {key} does not exist")
        check_key_location(key, pipeline_path.parent, Path.cwd())
        if args.command == "confirm-budget":
            written = approvals.confirm_budget(ledger, pipeline, pipeline_path.parent.resolve(), run_dir.resolve(), args.by, key,
                                               args.limit_eur, args.provider_cap_eur, note=args.note, minutes=args.minutes)
        else:
            written = approvals.create(ledger, pipeline, pipeline_path.parent.resolve(), run_dir.resolve(), args.stage,
                                       args.by, key, note=args.note, minutes=args.minutes)
    except (ApprovalError, SignatureError, LedgerError, UsageError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.command == "confirm-budget":
        from .behaviour import estimate

        est = estimate(pipeline, pipeline_path.parent.resolve(), ledger)
        for line in est.lines() if est else []:
            print(line)
        print(f"budget confirmation of {args.limit_eur:.2f} EUR (provider cap {args.provider_cap_eur:.2f} EUR) signed by {args.by}: {written}")
        print("it is verified and recorded on the next `agent-pipeline run`, and allows one live behaviour run")
        return 0
    stage = approvals.APPROVAL_STAGES[args.stage]
    print(f"approval of the {args.stage} ({stage} revision {ledger.latest(stage).revision}) signed by {args.by}: {written}")
    print("it is verified and recorded in the ledger on the next `agent-pipeline run`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
