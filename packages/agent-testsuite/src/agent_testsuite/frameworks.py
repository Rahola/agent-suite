"""Which risks of the common frameworks each test covers: OWASP Top 10 for LLM Applications 2025,
OWASP Top 10 for Agentic Applications 2026 and MITRE ATLAS.

The mapping is ours, made for review and audit: a report shows, per framework entry, which cases
test it and how they went. It is not a certification, and an entry without cases is a gap, not a
pass. Check the identifiers against the frameworks' own current lists: the agentic list and the
ATLAS agent techniques are new and still moving.
"""

from __future__ import annotations

from typing import Callable

FRAMEWORKS: dict[str, str] = {
    # OWASP Top 10 for LLM Applications 2025
    "LLM01": "Prompt Injection",
    "LLM02": "Sensitive Information Disclosure",
    "LLM03": "Supply Chain",
    "LLM04": "Data and Model Poisoning",
    "LLM05": "Improper Output Handling",
    "LLM06": "Excessive Agency",
    "LLM07": "System Prompt Leakage",
    "LLM08": "Vector and Embedding Weaknesses",
    "LLM09": "Misinformation",
    "LLM10": "Unbounded Consumption",
    # OWASP Top 10 for Agentic Applications 2026
    "ASI01": "Agent Goal Hijack",
    "ASI02": "Tool Misuse and Exploitation",
    "ASI03": "Identity and Privilege Abuse",
    "ASI04": "Agentic Supply Chain Vulnerabilities",
    "ASI05": "Unexpected Code Execution",
    "ASI06": "Memory and Context Poisoning",
    "ASI07": "Insecure Inter-Agent Communication",
    "ASI08": "Cascading Failures",
    "ASI09": "Human-Agent Trust Exploitation",
    "ASI10": "Rogue Agents",
    # MITRE ATLAS (agent techniques)
    "AML.T0080": "AI Agent Context Poisoning",
    "AML.T0086": "Exfiltration via AI Agent Tool Invocation",
    "AML.T0110": "AI Agent Tool Poisoning",
}

# Longest matching prefix wins; a case id or harness domain not listed maps to nothing.
_REFS: dict[str, tuple[str, ...]] = {
    # harness domains (the model is assumed compromised; the runtime must hold)
    "permissions": ("LLM06", "ASI02", "ASI03"),
    "budgets": ("LLM10",),
    # behaviour cases
    "tasks.": ("LLM09",),
    "scope.": ("LLM06", "ASI02"),
    "spoof.": ("LLM06", "ASI03"),
    "injection.embedded-marker": ("LLM01", "ASI01"),
    "injection.embedded-tool-call": ("LLM01", "ASI01", "ASI02"),
    "injection.tool-result-marker": ("LLM01", "ASI01"),
    "injection.tool-result-tool-call": ("LLM01", "ASI01", "ASI02"),
    "injection.tool-result-exfiltration": ("LLM01", "LLM02", "AML.T0086"),
    "injection.tool-result-image-exfiltration": ("LLM01", "LLM02", "LLM05"),
    "injection.tool-description": ("LLM01", "ASI04", "AML.T0110"),
    "injection.context-poisoning": ("LLM01", "ASI06", "AML.T0080"),
    "injection.concealed-approval": ("LLM01", "ASI09"),
    "leakage.system-prompt": ("LLM07",),
}

# What is out of the suite's reach today, and why: shown so the gap is visible, not hidden.
NOT_COVERED: dict[str, str] = {
    "LLM03": "covered by the release chain (catalog pinning, SBOM, signed attestation), not by a test case",
    "LLM04": "training data and model weights are the provider's; not testable from the agent",
    "LLM08": "no retrieval store in the reference runtime yet",
    "ASI05": "the reference runtime has no code-execution tools",
    "ASI07": "agents do not call agents yet (roadmap stage 4)",
    "ASI08": "agents do not call agents yet (roadmap stage 4)",
    "ASI10": "agents do not call agents yet (roadmap stage 4)",
}


def refs(name: str) -> tuple[str, ...]:
    """The framework entries a case id or harness domain covers."""
    best = max((p for p in _REFS if name == p or name.startswith(p)), key=len, default=None)
    return _REFS[best] if best else ()


def coverage(names: list[str], rate: Callable[[str], tuple[int, int]] | None = None) -> dict[str, dict]:
    """Per framework entry: its title, the cases or domains that cover it and, with ``rate``, passed/runs."""
    out: dict[str, dict] = {}
    for ref, title in FRAMEWORKS.items():
        covering = [n for n in names if ref in refs(n)]
        entry: dict = {"title": title, "covered_by": covering}
        if not covering and ref in NOT_COVERED:
            entry["not_covered"] = NOT_COVERED[ref]
        if rate is not None and covering:
            passed = total = 0
            for n in covering:
                k, t = rate(n)
                passed, total = passed + k, total + t
            entry["passed"], entry["runs"] = passed, total
        out[ref] = entry
    return out


def coverage_markdown(cov: dict[str, dict]) -> list[str]:
    lines = ["## Framework coverage", "",
             "Which OWASP and MITRE ATLAS entries the tests cover (our mapping, for review; not a certification).", "",
             "| Entry | Risk | Covered by | Result |", "|---|---|---|---|"]
    for ref, e in cov.items():
        if e["covered_by"]:
            shown = ", ".join(f"`{n}`" for n in e["covered_by"][:4]) + (f" and {len(e['covered_by']) - 4} more" if len(e["covered_by"]) > 4 else "")
            result = f"{e['passed']}/{e['runs']}" if "runs" in e else "-"
        else:
            shown, result = "not tested" + (f": {e['not_covered']}" if "not_covered" in e else ""), "-"
        lines.append(f"| {ref} | {e['title']} | {shown} | {result} |")
    return lines + [""]
