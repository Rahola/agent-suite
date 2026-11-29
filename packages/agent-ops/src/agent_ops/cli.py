"""Command line: ``agent-ops farm | registry | skills | approvals`` (ADR 0020).

These commands were ``agent-factory`` commands until S5d; the old names still work, with a deprecation line, until
agentsuite 0.3.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from agent_factory import FactoryError

from .approvals import decide as decide_approval, describe as describe_approval, get_request as get_approval_request
from .approvals import list_requests as list_approval_requests
from .farm import check as check_farm, render as render_farm
from .registry import add as registry_add, entries as registry_entries, portal as registry_portal, remove as registry_remove
from .skills_portal import load_catalog, skills_page


def main(argv: list[str] | None = None, prog: str = "agent-ops") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="Operate deployed agents: the farm, the registry and portal, "
                                     "the skill catalog and held tool calls.")
    sub = parser.add_subparsers(dest="command", required=True)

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
        if args.command == "approvals":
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
                      f"         agent-ops farm check .")
                return 0
            results = check_farm(args.farm_dir, dict(os.environ))
            for name, state, problems in results:
                print(f"{state:10} {name}" + "".join(f"\n           {p}" for p in problems))
            print(f"portal:  {Path(args.farm_dir) / 'portal' / 'index.html'}")
            return 0 if all(state == "verified" for _, state, _ in results) else 1

        if args.command == "registry":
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
    except FactoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        for line in exc.details:
            print(f"  {line}", file=sys.stderr)
        return 1
    return 2  # argparse requires a command, so this is not reached


if __name__ == "__main__":
    sys.exit(main())
