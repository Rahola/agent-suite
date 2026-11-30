"""#53 PR 2 and PR 3 in the studio: Build (pipeline, approvals, audit package), held-call approvals and
Define (drafts within a budget, checks, approval). No real model is called: drafts use a scripted model.
"""

from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import yaml

from agent_factory import keygen
from agent_factory.cli import main as factory
from agent_runtime import AgentService, serve as serve_agent
from agent_spec import FARM_FORMAT, ModelTurn, ScriptedModel, ToolCall
from agent_studio.agents import Farm
from agent_studio.app import Studio, serve
from agent_studio.build import Builds
from agent_studio.config import load_config
from agent_studio.define import Workspace

ROOT = Path(__file__).resolve().parents[3]
EX = ROOT / "examples"
ORIGIN = "http://studio.test"
MAIL = {"to": "hr@example.com", "subject": "Hours", "body": "Core hours are 10-15."}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(url, data=None):
    opener = urllib.request.build_opener(NoRedirect)
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Origin": ORIGIN} if body is not None else {}, method="POST" if body is not None else "GET")
    try:
        with opener.open(req, timeout=60) as r:
            return r.status, r.headers.get("Location"), r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location"), exc.read().decode()


# --- a world: a pipeline, keys outside any repository, a farm with one agent, a workspace -------


@pytest.fixture
def world(tmp_path, capsys):
    src = tmp_path / "pipelines" / "handbook"
    for name in ("pipeline.example.yaml", "reference-agent.yaml", "org-policy.yaml", "tool-catalog.yaml", "reference-tasks.yaml"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(EX / name, src / name)
    text = (src / "pipeline.example.yaml").read_text()
    (src / "pipeline.yaml").write_text(text[: text.index("  - behaviour:")].replace("keys/example-approver.pub", "approver.pub"))
    pkey, ppub = keygen(tmp_path / "keys" / "pipeline")
    akey, apub = keygen(tmp_path / "keys" / "approver")
    shutil.copyfile(apub, src / "approver.pub")
    risk = yaml.safe_load((EX / "reference-risk.yaml").read_text())
    for r in risk["risks"]:  # no image in a test, so no SBOM or attestation; the ledger and catalog stay
        r["controls"] = [c for c in r["controls"] if not (c["kind"] == "release" and c["ref"] in ("sbom", "attestation"))]
    (src / "risk-assessment.yaml").write_text(yaml.safe_dump(risk, sort_keys=False))
    shutil.copytree(ROOT / "skills", tmp_path / "skills")
    config = {
        "pipeline_public_key": str(ppub), "pipeline_key_env": "STUDIO_PIPELINE_KEY",
        "pipelines": [{"name": "handbook", "file": "pipelines/handbook/pipeline.yaml", "run_dir": "runs/handbook",
                       "risk": "pipelines/handbook/risk-assessment.yaml"}],
        "users": {
            "you@example.com": {"may": ["build", "approve", "calls", "define"], "approver": "Example Approver",
                                "key_env": "STUDIO_KEY_YOU", "calls": ["handbook-assistant"]},
            "viewer@example.com": {},
            "builder@example.com": {"may": ["build"]},
        },
        "define": {"workspace": "workspace", "skills": "skills", "catalog": "pipelines/handbook/tool-catalog.yaml",
                   "budget_eur": 0.5, "max_output_tokens": 4000},
    }
    (tmp_path / "studio.yaml").write_text(yaml.safe_dump(config))
    env = {"STUDIO_PIPELINE_KEY": str(pkey), "STUDIO_KEY_YOU": str(akey)}
    capsys.readouterr()
    return {"base": tmp_path, "config": tmp_path / "studio.yaml", "env": env, "src": src, "run": tmp_path / "runs" / "handbook"}


class Drafter:
    """A scripted draft model: records what it was asked, answers with what the test set."""

    def __init__(self):
        self.answer, self.asked, self.made = "", [], []

    def factory(self, ref, max_output_tokens, providers):
        self.made.append((ref, max_output_tokens))
        model = ScriptedModel(lambda messages: self.asked.append(messages[0]["content"]) or
                              ModelTurn(text=self.answer, input_tokens=1200, output_tokens=800))
        return model


def start(world, user="you@example.com", farm=None, price=(0.1, 0.3)):
    config = load_config(world["config"])
    drafter = Drafter()
    ws = Workspace(config, model_factory=drafter.factory, price_of=lambda ref, providers: price)
    lines = []
    studio = Studio(farm, ORIGIN, local_user=user, config=config, builds=Builds(config, world["env"]), workspace=ws, log=lines.append)
    server = serve(studio, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return {"url": f"http://127.0.0.1:{server.server_address[1]}", "server": server, "studio": studio, "log": lines, "drafter": drafter}


@pytest.fixture
def you(world):
    s = start(world)
    yield s
    s["server"].shutdown()


@pytest.fixture
def viewer(world):
    s = start(world, user="viewer@example.com")
    yield s
    s["server"].shutdown()


# --- build -------------------------------------------------------------------------------------


def run_pipeline(s):
    assert call(s["url"] + "/build/handbook/run", {})[0] == 303
    s["studio"].builds.wait("handbook")


def test_the_pipeline_runs_is_approved_and_packaged_from_the_studio(you, world):
    run_pipeline(you)
    _, _, page = call(you["url"] + "/build/handbook")
    assert "waiting-approval" in page and "Approve the spec (revision 1) as Example Approver" in page
    assert "signature verified" in page and "pipeline_public_key" in page
    assert call(you["url"] + "/build/handbook/approve", {"which": "spec", "note": "read the grants", "minutes": "4"})[0] == 303
    assert "the spec approval is signed" in call(you["url"] + "/build/handbook")[2]
    run_pipeline(you)
    _, _, page = call(you["url"] + "/build/handbook")
    assert "status done" in page and "Make the audit package" in page
    assert call(you["url"] + "/build/handbook/package", {})[0] == 303
    _, _, page = call(you["url"] + "/build/handbook")
    assert "Audit package: handbook-assistant" in page and (world["base"] / "runs" / "handbook-audit" / "package.json").is_file()
    actions = [json.loads(line)["action"] for line in you["log"]]
    assert actions == ["build-run", "build-approve", "build-run", "build-package"]


def test_an_unlisted_user_only_uses_agents(viewer, you):
    """Review of #55: ADR 0019 decision 9, an unlisted user neither acts in nor reads Build and Define."""
    run_pipeline(you)
    you["drafter"].answer = POLICY
    call(you["url"] + "/define/policy/draft", {"name": "demo-policy", "doc1": GOVERNANCE})
    nav = call(viewer["url"] + "/")[2]
    assert 'href="/build"' not in nav and 'href="/define"' not in nav
    for path in ("/build", "/build/handbook", "/define", "/define/policy/demo-policy"):
        status, _, body = call(viewer["url"] + path)
        assert status == 403 and "may only use agents" in body, path
    for action, data in (("run", {}), ("approve", {"which": "spec"}), ("package", {})):
        status, _, body = call(viewer["url"] + f"/build/handbook/{action}", data)
        assert status == 403 and "studio.yaml does not give viewer@example.com" in body


def test_a_builder_reads_build_but_cannot_approve_or_define(world, you):
    run_pipeline(you)
    s = start(world, user="builder@example.com")
    try:
        _, _, page = call(s["url"] + "/build/handbook")
        assert "waiting-approval" in page and "Run the pipeline" in page and "Approve the spec" not in page
        assert call(s["url"] + "/build/handbook/approve", {"which": "spec"})[0] == 403
        assert call(s["url"] + "/define")[0] == 403
    finally:
        s["server"].shutdown()


def test_an_approval_is_refused_when_nothing_waits_or_the_key_is_missing(you, world):
    status, _, body = call(you["url"] + "/build/handbook/approve", {"which": "spec"})
    assert status == 400 and "no ledger" in body.lower()
    run_pipeline(you)
    you["studio"].builds.environ = {**world["env"], "STUDIO_KEY_YOU": ""}
    status, _, body = call(you["url"] + "/build/handbook/approve", {"which": "spec"})
    assert status == 400 and "$STUDIO_KEY_YOU is not set on the server" in body
    you["studio"].builds.environ = world["env"]
    assert call(you["url"] + "/build/handbook/approve", {"which": "agent"})[0] == 400  # nothing to approve there
    assert call(you["url"] + "/build/handbook/approve", {"which": "spec", "minutes": "-1"})[0] == 400


def test_a_ledger_signed_with_another_key_is_not_trusted(you, world):
    run_pipeline(you)
    other, _ = keygen(world["base"] / "keys" / "other")
    you["studio"].builds.environ = {**world["env"], "STUDIO_PIPELINE_KEY": str(other)}
    shutil.rmtree(world["run"])
    run_pipeline(you)  # a whole run signed with a key the studio does not trust
    _, _, page = call(you["url"] + "/build/handbook")
    assert "The ledger cannot be trusted" in page and "Approve the spec" not in page


# --- held calls --------------------------------------------------------------------------------


@pytest.fixture
def farm(tmp_path, capsys):
    bundle = tmp_path / "bundle"
    assert factory(["build", str(EX / "reference-agent.yaml"), "--out", str(bundle)]) == 0
    capsys.readouterr()

    def turn(messages):
        if messages[-1]["role"] == "user":
            return ModelTurn(text="I will send it.", tool_calls=[ToolCall("c1", "send_email", MAIL)])
        return ModelTurn(text="Waiting for approval.")

    model = ScriptedModel(turn)
    model.name = "scripted:test"
    agent = serve_agent(AgentService(bundle, model, token="run-token", approver_token="approver-token"), port=0, host="127.0.0.1")
    threading.Thread(target=agent.serve_forever, daemon=True).start()
    d = tmp_path / "farm"
    (d / "registry" / "agents").mkdir(parents=True)
    (d / "farm.json").write_text(json.dumps({"format": FARM_FORMAT, "name": "home", "agents": [{"name": "handbook-assistant", "port": agent.server_address[1],
                                                         "token_env": "T", "model": "scripted:test"}]}))
    yield Farm(d, {"T": "run-token", "AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT": "approver-token"}, via="local")
    agent.shutdown()


def held(s):
    call(s["url"] + "/agents/handbook-assistant/run", {"task": "email HR"})
    page = call(s["url"] + "/agents/handbook-assistant")[2]
    return page.split("/approvals/")[1].split('"')[0]


def test_an_approver_sees_the_exact_call_and_approves_it_once(world, farm):
    s = start(world, farm=farm)
    try:
        rid = held(s)
        _, _, page = call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}")
        assert "hr@example.com" in page and "untrusted, may be wrong or misleading" in page and "Approve: run this exact call once" in page
        digest = page.split('name="digest" value="')[1].split('"')[0]
        status, _, body = call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}",
                               {"decision": "approve", "digest": "sha256:" + "0" * 64, "note": ""})
        assert status == 400 and "look at the request again" in body  # only the call that was shown
        assert call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}", {"decision": "approve", "digest": digest})[0] == 303
        _, _, page = call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}")
        assert "approved" in page and "sent" in page and "you@example.com" in page and "Approve:" not in page
        assert json.loads(s["log"][-1])["action"] == "call-approve"
    finally:
        s["server"].shutdown()


def test_a_user_without_the_calls_right_cannot_decide(world, farm):
    s = start(world, user="viewer@example.com", farm=farm)
    try:
        rid = held(s)
        page = call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}")[2]
        assert "Approve:" not in page and "agent-ops approvals show" in page
        status, _, _ = call(s["url"] + f"/agents/handbook-assistant/approvals/{rid}", {"decision": "deny"})
        assert status == 403
    finally:
        s["server"].shutdown()


# --- define ------------------------------------------------------------------------------------

GOVERNANCE = "Section 4.3. Outbound communication must always be approved by a person before it is sent."
POLICY = """Here is the policy.

```yaml
apiVersion: agent-suite/v0.1
kind: Policy
metadata: {name: demo-policy, owner: governance, version: "1"}
rules:
  - id: GOV-1
    title: Outbound communication needs approval
    source: "Policy 4.3"
    quote: "Outbound communication must always be approved by a person before it is sent."
    check: require_approval
    tools: ["send_*"]
```

## Report
One rule found.
"""


def agent_answer(spec_changes: str = "") -> str:
    spec = (EX / "reference-agent.yaml").read_text().replace("name: handbook-assistant", "name: handbook") + spec_changes
    return f"```yaml\n{spec}```\n\n```yaml\n{(EX / 'reference-tasks.yaml').read_text()}```\n\nDesign notes here."


def draft_policy(s, name="demo-policy", answer=POLICY):
    s["drafter"].answer = answer
    return call(s["url"] + "/define/policy/draft", {"name": name, "title1": "AI policy", "doc1": GOVERNANCE})


def test_a_policy_is_drafted_checked_and_approved(you, world):
    status, location, _ = draft_policy(you)
    assert status == 303 and location == "/define/policy/demo-policy"
    assert you["drafter"].made == [("mistral:mistral-small-latest", 4000)]  # the output is capped for the bound
    assert "policy-from-governance" in you["drafter"].asked[0] or GOVERNANCE in you["drafter"].asked[0]
    _, _, page = call(you["url"] + "/define/policy/demo-policy")
    assert "validate</strong>: passed" in page and "policy sources --strict</strong>: passed" in page
    assert "0.00036 EUR" in page or "0.00036" in page  # 1200 x 0.1 + 800 x 0.3 per million
    assert call(you["url"] + "/define/policy/demo-policy/approve", {"note": ""})[0] == 303
    assert "Approved by you@example.com" in call(you["url"] + "/define/policy/demo-policy")[2]


def test_an_invented_quote_blocks_approval(you):
    draft_policy(you)
    edited = POLICY.split("```yaml\n")[1].split("```")[0].replace("must always be approved", "should ideally be approved")
    assert call(you["url"] + "/define/policy/demo-policy/save", {"file": "policy.yaml", "text": edited})[0] == 303
    _, _, page = call(you["url"] + "/define/policy/demo-policy")
    assert "policy sources --strict</strong>: failed" in page and "quote_not_found" in page
    status, _, body = call(you["url"] + "/define/policy/demo-policy/approve", {"note": ""})
    assert status == 400 and "fix these first" in body


def test_an_edit_needs_a_new_approval(you):
    draft_policy(you)
    call(you["url"] + "/define/policy/demo-policy/approve", {"note": ""})
    text = POLICY.split("```yaml\n")[1].split("```")[0]
    call(you["url"] + "/define/policy/demo-policy/save", {"file": "policy.yaml", "text": text + "\n"})
    assert "Not approved" in call(you["url"] + "/define/policy/demo-policy")[2]
    assert call(you["url"] + "/define/policy/demo-policy/save", {"file": "../../studio.yaml", "text": "x"})[0] == 400


def test_a_draft_over_budget_or_without_a_price_is_never_sent(world):
    for price, message in ((None, "has no price"), ((500.0, 500.0), "over the budget")):
        s = start(world, price=price)
        try:
            status, _, body = draft_policy(s)
            assert status == 400 and message in body and s["drafter"].made == []
        finally:
            s["server"].shutdown()


def test_an_answer_without_the_yaml_saves_nothing(you, world):
    you["drafter"].answer = "I cannot do that."
    status, _, body = call(you["url"] + "/define/policy/draft", {"name": "p", "doc1": GOVERNANCE})
    assert status == 400 and "nothing was saved" in body and not (world["base"] / "workspace" / "policies" / "p" / "policy.yaml").exists()


def test_an_agent_is_drafted_against_an_approved_policy_and_linted(you):
    draft_policy(you)
    call(you["url"] + "/define/policy/demo-policy/approve", {"note": ""})
    you["drafter"].answer = agent_answer()
    assert call(you["url"] + "/define/agent/draft", {"name": "handbook", "need": "Answer handbook questions.",
                                                      "policy": "demo-policy"})[0] == 303
    assert "=== The organisation policy ===" in you["drafter"].asked[-1] and "=== The tool catalog ===" in you["drafter"].asked[-1]
    _, _, page = call(you["url"] + "/define/agent/handbook")
    assert "lint</strong>: passed" in page and "tasks</strong>: passed" in page
    assert call(you["url"] + "/define/agent/handbook/approve", {"note": ""})[0] == 303
    # a revision that drops the approval is a lint violation, and approval is refused
    spec = you["studio"].workspace.read("agent", "handbook", "agent.yaml").replace("requires_approval: true", "requires_approval: false")
    call(you["url"] + "/define/agent/handbook/save", {"file": "agent.yaml", "text": spec})
    _, _, page = call(you["url"] + "/define/agent/handbook")
    assert "lint</strong>: failed" in page and "GOV-1" in page
    assert call(you["url"] + "/define/agent/handbook/approve", {"note": "fine"})[0] == 400


def test_an_agent_draft_is_given_the_spec_format_it_cannot_look_up(you):
    """The skill starts from `spec init`; the studio's model has no tools, so the template and schema are sent."""
    you["drafter"].answer = agent_answer()
    call(you["url"] + "/define/agent/draft", {"name": "handbook", "need": "Answer handbook questions."})
    sent = you["drafter"].asked[-1]
    template = sent.split("=== The Agent Spec template ===\n")[1].split("\n=== ")[0]
    assert yaml.safe_load(template)["metadata"]["name"] == "handbook" and "requires_approval" in template
    schema = json.loads(sent.split("=== The Agent Spec JSON Schema ===\n")[1].split("\n\n=== ")[0])
    assert schema["title"] == "Agent Spec v0.1" and schema["additionalProperties"] is False


def test_a_widening_needs_a_note(you):
    you["drafter"].answer = agent_answer()
    call(you["url"] + "/define/agent/draft", {"name": "handbook", "need": "Answer handbook questions."})
    assert call(you["url"] + "/define/agent/handbook/approve", {"note": ""})[0] == 303
    spec = you["studio"].workspace.read("agent", "handbook", "agent.yaml").replace("max_steps: 8", "max_steps: 12")
    call(you["url"] + "/define/agent/handbook/save", {"file": "agent.yaml", "text": spec})
    _, _, page = call(you["url"] + "/define/agent/handbook")
    assert "WIDENING budgets.max_steps" in page
    status, _, body = call(you["url"] + "/define/agent/handbook/approve", {"note": ""})
    assert status == 400 and "say why in the note" in body
    assert call(you["url"] + "/define/agent/handbook/approve", {"note": "the task needs more steps"})[0] == 303


def test_a_viewer_cannot_define(viewer):
    page = call(viewer["url"] + "/define")[2]
    assert "Draft the policy" not in page
    assert call(viewer["url"] + "/define/policy/draft", {"name": "x", "doc1": "y"})[0] == 403


def test_the_model_output_is_shown_as_text(you):
    draft_policy(you, answer=POLICY.replace("One rule found.", '<script>alert(1)</script><img src="https://x.example/a">'))
    page = call(you["url"] + "/define/policy/demo-policy")[2]
    assert "<script>alert" not in page and "&lt;script&gt;" in page and "<img" not in page


def test_the_example_configuration_loads():
    config = load_config(EX / "studio.example.yaml")
    assert config.may("You@Example.com", "approve") and not config.may("colleague@example.com", "define")
    assert config.may("nobody@example.com", "build") is False and config.pipeline("handbook").risk


@pytest.mark.parametrize("change, message", [
    ({"users": {"a@b.c": {"may": ["approve"]}}}, "needs approver"),
    ({"users": {"not-an-email": {}}}, "keyed by e-mail"),
    ({"users": {"a@b.c": {"may": ["root"]}}}, "may"),
    ({"pipeline_key_env": "lower"}, "pipeline_key_env"),
    ({"surprise": 1}, "surprise"),
])
def test_a_wrong_configuration_is_refused(tmp_path, change, message):
    path = tmp_path / "studio.yaml"
    path.write_text(yaml.safe_dump(change))
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_drafts_stop_at_the_daily_budget(world):
    config_data = yaml.safe_load(world["config"].read_text())
    config_data["define"]["daily_budget_eur"] = 0.006  # each draft's bound here is a few thousandths of a euro
    world["config"].write_text(yaml.safe_dump(config_data))
    s = start(world)
    try:
        codes = [draft_policy(s, name=f"p{i}")[0] for i in range(6)]
        assert codes[0] == 303 and 400 in codes and codes == sorted(codes)  # some go through, then all are refused
        assert "daily budget" in draft_policy(s, name="p9")[2] and len(s["drafter"].made) == codes.count(303)
        spent = json.loads((world["base"] / "workspace" / "spend.json").read_text())
        assert sum(spent.values()) <= 0.006
    finally:
        s["server"].shutdown()


def test_decide_checks_the_right_itself(world, farm):
    """Review of #55: the calls right is checked in agents.decide, not only by the page that calls it."""
    from agent_studio.agents import AgentError, decide

    config = load_config(world["config"])
    agent = farm.agent("handbook-assistant")
    with pytest.raises(AgentError, match="may not decide"):
        decide(farm, agent, "apr-" + "0" * 24, "deny", "viewer@example.com", "", "", config)


def test_an_unreadable_spend_file_stops_drafts(you, world):
    """Review of #55: the daily budget fails closed."""
    folder = world["base"] / "workspace"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spend.json").write_text("{not json")
    status, _, body = draft_policy(you)
    assert status == 400 and "spend is unknown" in body and you["drafter"].made == []
