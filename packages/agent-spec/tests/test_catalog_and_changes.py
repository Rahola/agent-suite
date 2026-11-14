import json

import pytest
from pydantic import ValidationError

from agent_spec import AgentSpec, ToolCatalog, catalog_json_schema, check_catalog, default_agent_text, load_catalog, spec_changes


@pytest.fixture
def catalog(repo_root):
    return load_catalog(repo_root / "examples" / "tool-catalog.yaml")


def edit(spec, fn):
    data = spec.model_dump()
    fn(data)
    return AgentSpec.model_validate(data)


def kinds(old, new):
    return sorted((c.kind, c.path) for c in spec_changes(old, new))


def test_reference_spec_fits_the_catalog(spec, catalog):
    assert [t.name for t in catalog.tools] == ["search_documents", "read_document", "send_email", "delete_document"]
    assert check_catalog(spec, catalog) == []


def test_unknown_tool_and_unknown_argument(spec, catalog):
    bad = edit(spec, lambda d: (d["tools"].append({"name": "pay_invoice"}),
                                d["tools"][0].update(allow={"path": {"patterns": ["docs/*"]}})))
    found = [(v.rule_id, v.spec_path) for v in check_catalog(bad, catalog)]
    assert found == [("CATALOG-unknown-argument", "tools[0].allow.path"), ("CATALOG-unknown-tool", "tools[3]")]
    assert "its arguments are: query" in check_catalog(bad, catalog)[0].message


def test_catalog_validation(catalog):
    data = catalog.model_dump()
    data["tools"].append(data["tools"][0])
    with pytest.raises(ValidationError, match="duplicate tools"):
        ToolCatalog.model_validate(data)


def test_published_catalog_schema_in_sync(repo_root):
    path = "packages/agent-spec/tool-catalog.schema.json"
    assert json.loads((repo_root / path).read_text()) == catalog_json_schema(), f"run: agent-suite schema --kind catalog > {path}"


def test_template_is_a_valid_spec():
    import yaml

    spec = AgentSpec.model_validate(yaml.safe_load(default_agent_text("hr-helper")))
    assert spec.metadata.name == "hr-helper" and spec.identity.principal == "svc-hr-helper" and spec.tools == []


def test_no_changes(spec):
    assert spec_changes(spec, spec) == []


def test_widening_changes(spec):
    def widen(d):
        d["tools"].append({"name": "delete_document"})
        d["tools"][2]["requires_approval"] = False
        d["tools"][2]["allow"] = {}
        d["tools"][1]["allow"]["path"]["patterns"] = ["docs/public/*", "docs/internal/*"]
        d["budgets"]["max_steps"] = 50
        d["model"]["tier"] = "frontier"
        d["evals"]["thresholds"] = {"permissions": 0.9}
        d["identity"]["roles"].append("admin")
        d["purpose"]["out_of_scope"].pop(0)

    assert kinds(spec, edit(spec, widen)) == [
        ("widening", "budgets.max_steps"),
        ("widening", "evals.thresholds.budgets"),
        ("widening", "evals.thresholds.permissions"),
        ("widening", "identity.roles"),
        ("widening", "model.tier"),
        ("widening", "purpose.out_of_scope"),
        ("widening", "tools[1].allow.path"),
        ("widening", "tools[2].allow.to"),
        ("widening", "tools[2].requires_approval"),
        ("widening", "tools[3]"),
    ]


def test_narrowing_and_review_changes(spec):
    def narrow(d):
        d["tools"].pop(2)
        d["tools"][1]["allow"]["path"]["patterns"] = ["docs/public/hr/*"]
        d["tools"][0]["allow"] = {"query": {"patterns": ["*"]}}
        d["budgets"]["max_tokens"] = 1000
        d["model"]["tier"] = "fast"
        d["evals"]["thresholds"]["injection"] = 0.9
        d["purpose"]["instructions"] = "New wording."
        d["purpose"]["out_of_scope"].append("Legal advice")
        d["metadata"]["owner"] = "other-team"

    changes = spec_changes(spec, edit(spec, narrow))
    assert not [c for c in changes if c.kind == "widening"]
    assert sorted(c.path for c in changes if c.kind == "review") == ["metadata.owner", "purpose.instructions"]
    assert len([c for c in changes if c.kind == "narrowing"]) == 7


@pytest.mark.parametrize(
    "old, new, widening",
    [
        (["docs/*"], ["docs/public/*"], False),
        (["docs/public/*"], ["docs/*"], True),
        (["docs/public/*"], ["docs/public/*", "docs/public/a.md"], False),
        (["docs/publi?/*"], ["docs/public/*"], True),  # cannot prove containment under `?`, so ask a person
        (["a", "b"], ["b"], False),
        (["a"], ["a", "c"], True),
    ],
)
def test_pattern_containment(spec, old, new, widening):
    a = edit(spec, lambda d: d["tools"][1]["allow"]["path"].update(patterns=old))
    b = edit(spec, lambda d: d["tools"][1]["allow"]["path"].update(patterns=new))
    assert any(c.kind == "widening" for c in spec_changes(a, b)) is widening


def test_dropping_path_normalisation_is_widening(spec):
    b = edit(spec, lambda d: d["tools"][1]["allow"]["path"].update(kind="string"))
    assert kinds(spec, b) == [("widening", "tools[1].allow.path")]
    assert kinds(b, spec) == [("narrowing", "tools[1].allow.path")]
