"""Every file format agent-suite writes, named in one place (ADR 0020, S2).

A reader checks the ``format`` of a file before trusting its contents; a writer stamps it. A new
version of a format gets a new constant here, never a second definition somewhere else
(``packages/agent-spec/tests/test_contracts.py`` checks that no other module in ``packages/``, ``tools/`` or
``examples/`` spells a format string).
"""

BUNDLE_FORMAT = "agent-suite/bundle-v0.1"  # bundle.json (ADR 0010)
LEDGER_FORMAT = "agent-suite/run-v0.1"  # ledger.json of a pipeline run (ADR 0015)
APPROVAL_FORMAT = "agent-suite/approval-v0.1"  # a signed spec or agent approval (ADR 0015)
BUDGET_FORMAT = "agent-suite/budget-confirmation-v0.1"  # a signed budget confirmation (ADR 0015)
AUDIT_PACKAGE_FORMAT = "agent-suite/audit-package-v0.1"  # package.json of an audit package (ADR 0017)
REGISTRY_ENTRY_FORMAT = "agent-suite/registry-entry-v0.1"  # one deployed agent in a registry (ADR 0013)
FARM_FORMAT = "agent-suite/farm-v0.1"  # farm.json of a rendered farm (ADR 0014)
SKILL_RESULT_FORMAT = "agent-suite/skill-result-v0.2"  # a recorded skill-test result

FORMATS = {
    "bundle": BUNDLE_FORMAT, "ledger": LEDGER_FORMAT, "approval": APPROVAL_FORMAT, "budget-confirmation": BUDGET_FORMAT,
    "audit-package": AUDIT_PACKAGE_FORMAT, "registry-entry": REGISTRY_ENTRY_FORMAT, "farm": FARM_FORMAT,
    "skill-result": SKILL_RESULT_FORMAT,
}
