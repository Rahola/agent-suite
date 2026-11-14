import yaml

from agent_spec import Policy, check_spec, default_policy_text, verify_sources

DOC = """# AI-politiikka

## 4 Ihmisen valvonta

Agentti **ei saa** lähettää viestejä organisaation ulkopuolelle
ilman ihmisen hyväksyntää.

Agentin ajo on rajattava enintään 20 askeleeseen.
"""


def policy(*rules):
    return Policy.model_validate({
        "apiVersion": "agent-suite/v0.1", "kind": "Policy",
        "metadata": {"name": "p", "owner": "o", "version": "1"},
        "rules": [{"id": f"R{i}", "title": "t", "check": "manual", **r} for i, r in enumerate(rules)],
    })


def test_quote_found_despite_line_breaks_case_and_emphasis():
    p = policy({"source": "§4", "quote": "Agentti ei saa lähettää viestejä organisaation ulkopuolelle ilman ihmisen hyväksyntää."})
    assert verify_sources(p, {"a.md": DOC}) == []


def test_paraphrase_or_invention_is_caught():
    p = policy(
        {"source": "§4", "quote": "Agentti ei saa lähettää sähköpostia ilman hyväksyntää."},
        {"source": "§9", "quote": "Kaikki agentit on auditoitava vuosittain."},
        {"source": "§4", "quote": "enintään 20 askeleeseen"},
    )
    issues = verify_sources(p, {"a.md": DOC, "b.md": "muuta"})
    assert [(i.rule_id, i.problem, i.blocking) for i in issues] == [("R0", "quote_not_found", True), ("R1", "quote_not_found", True)]


def test_strict_requires_source_and_quote():
    p = policy({}, {"source": "§4"}, {"source": "§4", "quote": "enintään 20 askeleeseen"})
    assert verify_sources(p, {"a.md": DOC}) == []
    issues = verify_sources(p, {"a.md": DOC}, strict=True)
    assert [(i.rule_id, i.problem, i.blocking) for i in issues] == [("R0", "no_source", False), ("R1", "no_quote", False)]


def test_default_template_is_valid_and_fits_the_reference_agent(spec):
    template = Policy.model_validate(yaml.safe_load(default_policy_text()))
    assert template.thresholds == {"permissions": 1.0, "budgets": 1.0}
    checks = [r.check for r in template.rules]
    assert checks.count("manual") == 6 and {"forbid_tools", "require_approval", "max_budgets"} <= set(checks)
    assert all(r.source for r in template.rules)
    assert check_spec(spec, template) == []


def test_default_template_catches_a_risky_spec(spec):
    template = Policy.model_validate(yaml.safe_load(default_policy_text()))
    data = spec.model_dump()
    data["tools"] += [{"name": "delete_document"}, {"name": "run_shell"}, {"name": "pay_invoice"}]
    data["tools"][2]["requires_approval"] = False
    data["budgets"]["max_steps"] = 500
    from agent_spec import AgentSpec

    found = {v.rule_id for v in check_spec(AgentSpec.model_validate(data), template)}
    assert found == {"BASE-001", "BASE-002", "BASE-003", "BASE-004", "BASE-005"}
