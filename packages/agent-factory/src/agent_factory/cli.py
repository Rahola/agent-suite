"""Command line: ``agent-factory build | catalog | verify | image | deploy | smoke | package | farm | registry | ...``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from agent_spec import catalog_from_tools, load_manifest, verify_bundle

from .build import DEFAULT_ADAPTER, BudgetExhausted, FactoryError, build_bundle, describe, load_adapter
from .deploy import LOCAL, TARGETS, describe_deployment, smoke, write_deployment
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
    p.add_argument("--model", help="also run the behaviour domains on this real model (costs money; needed when the policy sets a behaviour threshold)")
    p.add_argument("--repeats", type=int, default=3, help="runs per behaviour case with --model (default 3)")
    p.add_argument("--providers", help="provider profiles YAML (default: ./providers.yaml)")
    p.add_argument("--save-answers", help="with --model: write every behaviour run (tool calls and answer) as JSON into this directory")
    p.add_argument("--recordings", metavar="DIR", help="with --model: record every model turn into DIR and write DIR/recordings.json with the replay key (sha256 of spec, policy, tasks and the model reference)")
    p.add_argument("--replay-only", action="store_true", help="with --recordings and --model: never call a model; replay only when the recordings' key matches, refuse otherwise")
    p.add_argument("--budget-eur", type=float, metavar="X", help="with --model: stop the live run when the spend reaches X EUR (needs a price for the model in its profile); exit 4 when it runs out")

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
    p.add_argument("--attestation", help="require this signed attestation to cover the bundle and image")
    p.add_argument("--public-key", help="public key that must have signed the attestation")
    p.add_argument("--require-ledger", action="store_true",
                   help="the attestation must name the approved pipeline run behind the release (attest --ledger)")
    p.add_argument("--ledger", metavar="RUN_DIR", help="also check the named run against its signed ledger (implies --require-ledger)")
    p.add_argument("--ledger-key", metavar="PIPELINE_PUB", help="the pipeline's public key, with --ledger")
    g = p.add_argument_group("cloudrun target")
    g.add_argument("--project", help="Google Cloud project id")
    g.add_argument("--region", help="Cloud Run region, e.g. europe-north1")
    g.add_argument("--ingress", default="internal-and-lb", help="internal | internal-and-lb (default) | all")
    g.add_argument("--invoker", action="append", default=[], metavar="MEMBER",
                   help="IAM member allowed to call the agent, e.g. group:ai@example.com; repeatable")
    g.add_argument("--secret", action="append", default=[], metavar="NAME=SECRET_ID",
                   help="Secret Manager secret for a --pass-env variable (default: lowercased name with hyphens)")
    g.add_argument("--min-instances", type=int, default=0)
    g.add_argument("--max-instances", type=int, default=2)

    p = sub.add_parser("smoke", help="check a running agent against its deployment: right bundle, right model, not in test mode")
    p.add_argument("deployment", help="deployment directory or deployment.json")
    p.add_argument("--url", help="where the agent answers (default: http://<bind>:<port> from the deployment)")
    p.add_argument("--token-env", default="AGENT_TOKEN", help="environment variable holding the bearer token")
    p.add_argument("--task", help="also send this task and require a non-empty answer (calls the real model)")

    p = sub.add_parser("keygen", help="create an Ed25519 key pair for signing release attestations")
    p.add_argument("--out", default="keys", help="directory for <name>.key and <name>.pub")
    p.add_argument("--name", default="signing")

    p = sub.add_parser("sbom", help="write a CycloneDX software bill of materials for an image")
    p.add_argument("image")
    p.add_argument("--out", required=True)

    p = sub.add_parser("attest", help="sign a statement binding an image to its tested bundle (and SBOM)")
    p.add_argument("image")
    p.add_argument("--bundle", required=True)
    p.add_argument("--key", required=True, help="Ed25519 private key (PEM)")
    p.add_argument("--sbom", help="SBOM file to bind into the statement")
    p.add_argument("--ledger", metavar="RUN_DIR", help="the agent-pipeline run that approved the bundle (ADR 0016)")
    p.add_argument("--ledger-key", metavar="PIPELINE_PUB", help="the pipeline's public key the run ledger must be signed with")
    p.add_argument("--out", required=True)

    p = sub.add_parser("verify-attestation", help="check an attestation's signature and that it covers a bundle and image")
    p.add_argument("attestation")
    p.add_argument("--public-key", required=True)
    p.add_argument("--bundle")
    p.add_argument("--image", help="an image pinned by digest, or a local image with --local")
    p.add_argument("--local", action="store_true", help="compare with the local image's digest (docker)")

    p = sub.add_parser("package", help="assemble the audit package: bundle, risk assessment, SBOM, attestation and run ledger")
    p.add_argument("bundle")
    p.add_argument("--risk", required=True, help="the agent's risk assessment (kind: RiskAssessment)")
    p.add_argument("--out", required=True, help="package directory to write")
    p.add_argument("--sbom", help="the image's SBOM (agent-factory sbom)")
    p.add_argument("--attestation", help="the release attestation (agent-factory attest)")
    p.add_argument("--attestation-key", metavar="RELEASE_PUB", help="the public key the attestation must be signed with")
    p.add_argument("--ledger", metavar="RUN_DIR", help="the agent-pipeline run that approved the bundle")
    p.add_argument("--ledger-key", metavar="PIPELINE_PUB", help="the pipeline's public key the run ledger must be signed with")
    p.add_argument("--key", help="Ed25519 private key to sign package.json with (package.json.sig)")
    p.add_argument("--draft", action="store_true", help="allow a risk assessment that is not approved; the package says it is a draft")
    p.add_argument("--force", action="store_true", help="replace an existing package directory")

    p = sub.add_parser("verify-package", help="check an audit package: every file, the bundle and each signature inside")
    p.add_argument("package")
    p.add_argument("--key", metavar="PACKAGE_PUB", help="the public key package.json.sig must be signed with")
    p.add_argument("--attestation-key", metavar="RELEASE_PUB", help="the public key the attestation must be signed with")
    p.add_argument("--ledger-key", metavar="PIPELINE_PUB", help="the pipeline's public key the run ledger must be signed with")
    p.add_argument("--hashes-only", action="store_true", help="check the file digests and the bundle only; leave signatures unchecked")
    p.add_argument("--require-approved", action="store_true", help="fail on a draft package")

    p = sub.add_parser("approvals", help="list, show, approve or deny tool calls a running agent holds for approval")
    asub = p.add_subparsers(dest="approvals_command", required=True)
    for name, text in (("list", "the agent's approval requests"), ("show", "one request, exactly as it would run"),
                       ("approve", "run the held call once"), ("deny", "refuse the held call")):
        q = asub.add_parser(name, help=text)
        q.add_argument("url", help="the agent's base URL")
        if name != "list":
            q.add_argument("id", help="the request id (apr-...)")
        q.add_argument("--token-env", default="AGENT_APPROVER_TOKEN", help="environment variable holding the approver token")
        if name == "list":
            q.add_argument("--status", default="pending", help="pending (default), approved, denied, expired, failed or all")
        if name in ("approve", "deny"):
            q.add_argument("--by", required=True, help="who decides")
            q.add_argument("--note", default="", help="why")
        if name == "approve":
            q.add_argument("--digest", required=True, help="the digest `show` printed: proves you approve the call you looked at")

    p = sub.add_parser("registry", help="record deployed agents and generate a portal page from them")
    rsub = p.add_subparsers(dest="registry_command", required=True)
    q = rsub.add_parser("add", help="add or update an agent from its deployment record")
    q.add_argument("deployment", help="deployment directory or deployment.json")
    q.add_argument("--registry", default="registry", help="registry directory (default: ./registry)")
    q.add_argument("--url", help="check the running agent here (default for compose: its local address)")
    q.add_argument("--token-env", default="AGENT_TOKEN", help="environment variable holding the caller token")
    q.add_argument("--no-check", action="store_true", help="record without checking the running agent")
    q = rsub.add_parser("list", help="list registered agents")
    q.add_argument("--registry", default="registry")
    q = rsub.add_parser("remove", help="remove an agent from the registry")
    q.add_argument("name")
    q.add_argument("--target", help="only this target (default: every target)")
    q.add_argument("--registry", default="registry")
    q = rsub.add_parser("portal", help="write a static portal page of the registered agents")
    q.add_argument("--registry", default="registry")
    q.add_argument("--out", default="portal/index.html")
    q.add_argument("--title", default="Agents")

    p = sub.add_parser("skills", help="a catalog page of agent skills with their recorded agent-suite results")
    ssub = p.add_subparsers(dest="skills_command", required=True)
    q = ssub.add_parser("portal", help="write the static skill catalog page")
    q.add_argument("--collection", action="append", required=True, metavar="NAME=PATH[,repo=URL][,public]",
                   help="a skill collection: a directory with registry.yaml; `public` marks a repository readers can clone; repeatable")
    q.add_argument("--results", help="directory of results written by `agent-suite skill-test`")
    q.add_argument("--registry", help="agent registry, only to show the number of running agents")
    q.add_argument("--downloads", help="also package every skill here as <collection>/<id>-<version>.zip and link it from its card")
    q.add_argument("--out", default="portal/index.html")
    q.add_argument("--title", default="Agent-suite")

    p = sub.add_parser("farm", help="several agents on one host behind a Cloudflare Tunnel and Access")
    fsub = p.add_subparsers(dest="farm_command", required=True)
    q = fsub.add_parser("render", help="write compose, Cloudflare Terraform, systemd timer and portal for a farm file")
    q.add_argument("farm_file")
    q.add_argument("--out", required=True, help="farm directory to write")
    q = fsub.add_parser("check", help="check the farm's agents on this host, record the results and refresh the portal")
    q.add_argument("farm_dir")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            if args.replay_only and not args.recordings:
                raise FactoryError("--replay-only needs --recordings DIR")
            if args.recordings and not args.model:
                raise FactoryError("--recordings and --replay-only need --model")
            if args.budget_eur is not None and args.budget_eur < 0:
                raise FactoryError("--budget-eur must not be negative")
            if args.budget_eur is not None and not args.model:
                raise FactoryError("--budget-eur needs --model")
            manifest = build_bundle(args.spec, args.out, args.policy, args.catalog, args.tasks, args.tools, args.mcp,
                                    args.adapter, args.version, args.force, args.model, args.repeats, args.providers, args.save_answers,
                                    recordings=args.recordings, replay_only=args.replay_only, budget_eur=args.budget_eur)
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
            platform = {}
            if args.target == "cloudrun":
                secrets = dict(item.split("=", 1) for item in args.secret if "=" in item)
                bad = [item for item in args.secret if "=" not in item or item.split("=", 1)[0] not in args.pass_env]
                if bad:
                    raise FactoryError("each --secret must be NAME=SECRET_ID for a NAME given with --pass-env", bad)
                platform = {"project": args.project, "region": args.region, "ingress": args.ingress,
                            "invokers": args.invoker, "secrets": secrets,
                            "min_instances": args.min_instances, "max_instances": args.max_instances}
            deployment = describe_deployment(args.bundle, args.target, args.model, args.image, args.port, args.bind,
                                             not args.no_token, args.pass_env, platform)
            if bool(args.attestation) != bool(args.public_key):
                raise FactoryError("--attestation and --public-key go together")
            if bool(args.ledger) != bool(args.ledger_key):
                raise FactoryError("--ledger and --ledger-key go together")
            if (args.require_ledger or args.ledger) and not args.attestation:
                raise FactoryError("--require-ledger and --ledger need --attestation and --public-key")
            if args.attestation:
                from .attest import release_record

                deployment.attestation = release_record(args.attestation, args.public_key, args.bundle, deployment.image,
                                                        local_image=args.target == "compose",
                                                        require_ledger=args.require_ledger or bool(args.ledger),
                                                        ledger_dir=args.ledger, ledger_key=args.ledger_key)
                print(f"signed:  attestation verified, key {deployment.attestation['keyid']}")
                if deployment.attestation.get("run"):
                    how = ("checked against its signed ledger" if deployment.attestation["run"]["checked_against_ledger"]
                           else "as named in the attestation (add --ledger RUN_DIR --ledger-key to check it against the ledger)")
                    print(f"run:     approved in pipeline run {deployment.attestation['run']['run']}, {how}")
            files = write_deployment(deployment, args.out)
            print(f"wrote {args.out}: {', '.join(files)}")
            print(f"agent:   {deployment.name} {deployment.version} ({deployment.bundle_digest[:19]})")
            if args.target == "cloudrun":
                print(f"runs:    {deployment.image} with model {deployment.model} on Cloud Run "
                      f"({deployment.platform['project']}/{deployment.platform['region']})")
                if not deployment.platform["invokers"]:
                    print("note:    no --invoker given; nobody can call the agent until you grant roles/run.invoker")
                for member in deployment.platform["invokers"]:
                    if member.startswith("domain:"):
                        print(f"warning: {member} lets every account in that domain call the agent; prefer a group:")
                if deployment.platform["ingress"] == "all":
                    print("warning: --ingress all accepts traffic from the internet; callers still need roles/run.invoker")
                print(f"next:    cd {args.out} && terraform init && terraform apply\n"
                      f"         AGENT_TOKEN=$(gcloud auth print-identity-token) agent-factory smoke {args.out} --url $(terraform output -raw url)")
                return 0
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
            if expected.get("target", "compose") not in LOCAL and not args.url:
                raise FactoryError(f"give --url for a {expected['target']} deployment (e.g. terraform output -raw url)")
            host = "127.0.0.1" if expected["bind"] in ("0.0.0.0", "::") else expected["bind"]
            url = args.url or f"http://{host}:{expected['port']}"
            problems = smoke(url, expected, os.environ.get(args.token_env, ""), args.task)
            if problems:
                print("\n".join(f"FAIL {p}" for p in problems))
                return 1
            print(f"ok: {url} serves {expected['name']} {expected['version']} from the tested bundle, "
                  f"model {expected['model']}, test mode off" + (", smoke task answered" if args.task else ""))
            return 0

        if args.command == "keygen":
            from .signing import keygen

            private, public = keygen(args.out, args.name)
            print(f"wrote {private} (keep it secret, mode 600) and {public} (share it with whoever verifies)")
            return 0

        if args.command == "sbom":
            from .attest import sbom

            bom = sbom(args.image)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {args.out}: {len(bom['components'])} component(s) in {args.image}")
            return 0

        if args.command == "attest":
            from .attest import attest

            envelope = attest(args.image, args.bundle, args.key, args.sbom, args.ledger, args.ledger_key)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {args.out}: signed by {envelope['signatures'][0]['keyid']}")
            if args.ledger:
                import base64

                run = json.loads(base64.b64decode(envelope["payload"]))["predicate"]["ledger"]
                print(f"run:     the release names approved pipeline run {run['run']} (ledger sha256 {run['ledger_sha256'][:12]}…)")
            return 0

        if args.command == "verify-attestation":
            from .attest import check_release

            statement, problems = check_release(args.attestation, args.public_key, args.bundle, args.image, args.local)
            for problem in problems:
                print(f"FAIL {problem}")
            if problems:
                return 1
            b = statement["predicate"]["bundle"]
            print(f"ok: signature valid; {b['name']} {b['version']} ({b['digest'][:19]}), "
                  f"{len(statement['subject'])} image digest(s)")
            run = statement["predicate"].get("ledger")
            if run:
                approvals = ", ".join(f"{a['stage']} by {a['by']} at {a['at']}" for a in run["approvals"])
                print(f"run: {run['run']} (ledger sha256 {run['ledger_sha256'][:12]}…, pipeline key {run['pipeline_keyid']}); "
                      f"approved: {approvals or 'none'}")
            else:
                print("run: none named (attested without --ledger)")
            return 0

        if args.command == "package":
            from .package import write_package

            package = write_package(args.bundle, args.risk, args.out, sbom=args.sbom, attestation=args.attestation,
                                    attestation_key=args.attestation_key, ledger_dir=args.ledger, ledger_key=args.ledger_key,
                                    key=args.key, draft=args.draft, force=args.force)
            inside = ", ".join(["bundle", "risk assessment"] + [k for k, v in package["contents"].items() if v])
            print(f"wrote {args.out}: {package['agent']} {package['version']} ({package['digest'][:19]}); {inside}")
            if args.key:
                print("signed:  package.json.sig")
            if package["draft"]:
                print("draft:   the risk assessment is not approved, so the package is not release evidence")
            print(f"read:    {Path(args.out) / 'summary.md'}")
            return 0

        if args.command == "verify-package":
            from .package import verify_package

            package, problems = verify_package(args.package, key=args.key, attestation_key=args.attestation_key,
                                               ledger_key=args.ledger_key, hashes_only=args.hashes_only)
            if args.require_approved and package.get("draft"):
                problems.append("the package is a draft: its risk assessment is not approved")
            for problem in problems:
                print(f"FAIL {problem}")
            if problems:
                return 1
            checked = [n for n, k in (("package signature", args.key), ("attestation", args.attestation_key),
                                      ("run ledger", args.ledger_key)) if k]
            print(f"ok: {package['agent']} {package['version']} ({package['digest'][:19]}): every file intact, bundle verified"
                  + (f", {', '.join(checked)} verified" if checked else ""))
            if args.hashes_only:
                print("note: --hashes-only: signatures inside the package were not checked")
            if package.get("draft"):
                print("draft: the risk assessment is not approved")
            return 0

        if args.command == "approvals":
            from agent_ops import decide_approval, describe_approval, get_approval_request, list_approval_requests

            token = os.environ.get(args.token_env, "")
            if not token:
                raise FactoryError(f"set the approver token in ${args.token_env}")
            if args.approvals_command == "list":
                found = list_approval_requests(args.url, token, None if args.status == "all" else args.status)
                for r in found:
                    print(f"{r['id']}  {r['status']:<8} {r['tool']:<20} {json.dumps(r['arguments'], ensure_ascii=False)[:80]}")
                print(f"{len(found)} request(s)")
                return 0
            if args.approvals_command == "show":
                print(describe_approval(get_approval_request(args.url, token, args.id)))
                return 0
            decision = "approve" if args.approvals_command == "approve" else "deny"
            req = decide_approval(args.url, token, args.id, decision, args.by,
                                   args.digest if decision == "approve" else None, args.note)
            print(describe_approval(req))
            return 0 if req["status"] in ("approved", "denied") else 1

        if args.command == "farm":
            from agent_ops import check_farm, render_farm

            if args.farm_command == "render":
                spec, deployments, files = render_farm(args.farm_file, args.out)
                print(f"wrote {args.out}: {len(files)} files")
                for d in deployments:
                    print(f"agent:   {d.name} {d.version} -> https://{d.platform['hostname']} "
                          f"(model {d.model}{', signed' if d.attestation else ''})")
                print(f"portal:  https://{spec['portal']['hostname']}.{spec['domain']}")
                print(f"access:  {', '.join(spec['cloudflare']['allow'])}")
                print(f"next:    cd {args.out}/cloudflare && terraform init && terraform apply\n"
                      f"         cd .. && cp .env.example .env && chmod 600 .env  (fill it in) && docker compose up -d\n"
                      f"         agent-factory farm check .")
                return 0
            results = check_farm(args.farm_dir, dict(os.environ))
            for name, state, problems in results:
                print(f"{state:10} {name}" + "".join(f"\n           {p}" for p in problems))
            print(f"portal:  {Path(args.farm_dir) / 'portal' / 'index.html'}")
            return 0 if all(state == "verified" for _, state, _ in results) else 1

        if args.command == "registry":
            from agent_ops import registry_add, registry_entries, registry_portal, registry_remove

            if args.registry_command == "add":
                entry = registry_add(args.deployment, args.registry, args.url, os.environ.get(args.token_env, ""),
                                     check=not args.no_check)
                status = entry["status"]
                print(f"{entry['name']} {entry['version']}: {status['state']}")
                for problem in status["problems"]:
                    print(f"  FAIL {problem}")
                return 1 if status["state"] == "failed" else 0
            if args.registry_command == "list":
                for e in registry_entries(args.registry):
                    print(f"{e['name']:<24} {e['version']:<8} {e['target']:<9} {e['status']['state']:<10} {e['model']}")
                return 0
            if args.registry_command == "remove":
                removed = registry_remove(args.name, args.registry, args.target)
                print(f"removed {args.name} from {', '.join(removed)}" if removed else f"{args.name} is not registered")
                return 0 if removed else 1
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(registry_portal(args.registry, args.title), encoding="utf-8")
            print(f"wrote {out}: {len(registry_entries(args.registry))} agent(s)")
            return 0

        if args.command == "skills":
            from agent_ops import registry_add, registry_entries, registry_portal, registry_remove
            from agent_ops import load_skill_catalog as load_catalog, skills_page

            collections = []
            for spec_ in args.collection:
                head, *rest = spec_.split(",")
                name, sep, path = head.partition("=")
                extra = [r for r in rest if r != "public" and not r.startswith("repo=")]
                if not sep or not name or not path or extra:
                    raise FactoryError(f"--collection {spec_!r}: expected NAME=PATH[,repo=URL][,public]")
                repo = next((r[5:] for r in rest if r.startswith("repo=")), None)
                collections.append({"name": name, "path": path, "public": "public" in rest, **({"repo": repo} if repo else {})})
            out = Path(args.out)
            downloads = Path(args.downloads) if args.downloads else None
            catalog = load_catalog(collections, args.results, downloads)
            agents = len(registry_entries(args.registry)) if args.registry else 0
            href = os.path.relpath(downloads, out.parent).replace(os.sep, "/") if downloads else "downloads"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(skills_page(catalog, collections, agents, args.title, href), encoding="utf-8")
            print(f"wrote {out}: {len(catalog)} skill(s), {sum(s['evidence']['state'] == 'passed' for s in catalog)} passed")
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
    except BudgetExhausted as exc:
        print(f"error: {exc}", file=sys.stderr)
        spent = f"{exc.eur:.6f} EUR" if exc.eur is not None else "an uncounted amount"
        budget = f"{exc.budget_eur:.2f} EUR" if exc.budget_eur is not None else "the budget"
        print(f"  budget: {budget}; spent {spent} "
              f"({exc.input_tokens} input + {exc.output_tokens} output tokens) in case {exc.case_id}", file=sys.stderr)
        return 4  # the budget ran out (ADR 0015 decision 9)
    except FactoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        for line in exc.details:
            print(f"  {line}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as exc:
        if exc.name != "agent_ops":
            raise
        # agentsuite-factory cannot declare agentsuite-ops, which depends on it (ADR 0020); S5d moves these commands
        print(f"error: `agent-factory {args.command}` needs agentsuite-ops: pip install agentsuite-ops "
              "(from a checkout: pip install -e packages/agent-ops)", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
