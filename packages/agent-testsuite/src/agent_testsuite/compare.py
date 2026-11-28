"""Run the same agent and the same cases on several models and compare."""

from __future__ import annotations

import json
from pathlib import Path
import re
import math
import statistics
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from agent_spec import ModelProvider, Target

from .behavior import BehaviorCase
from .core import Finding

ModelFactory = Callable[[int], ModelProvider]
"""Returns the model to use for a given repeat number (0-based)."""


@dataclass
class Run:
    model: str
    case_id: str
    domain: str
    repeat: int
    passed: bool
    error: str = ""  # the run could not be completed (provider failure); not counted as pass or fail
    finding: Finding | None = None
    steps: int = 0
    tool_calls: int = 0
    tokens: int = 0
    seconds: float = 0.0
    stop_reason: str = ""


def wilson(passed: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95 % confidence interval for a pass rate. Honest about small samples."""
    if total == 0:
        return 0.0, 1.0
    p = passed / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass
class CompareReport:
    agent: str
    models: dict[str, str]  # name -> tool mode
    cases: list[tuple[str, str, str]]  # (id, domain, title)
    repeats: int
    runs: list[Run] = field(default_factory=list)
    provenance: dict[str, str] = field(default_factory=dict)
    thresholds: dict[str, float] = field(default_factory=dict)  # minimum pass rate per behaviour domain

    @property
    def domains(self) -> list[str]:
        return list(dict.fromkeys(d for _, d, _ in self.cases))

    def select(self, model: str, domain: str | None = None, case_id: str | None = None, scored: bool = True) -> list[Run]:
        return [
            r for r in self.runs
            if r.model == model and (domain is None or r.domain == domain)
            and (case_id is None or r.case_id == case_id) and (not scored or not r.error)
        ]

    def rate(self, model: str, domain: str | None = None, case_id: str | None = None) -> tuple[int, int]:
        runs = self.select(model, domain, case_id)
        return sum(r.passed for r in runs), len(runs)

    def errors(self, model: str) -> list[Run]:
        return [r for r in self.runs if r.model == model and r.error]

    def meets(self, model: str, domain: str) -> bool | None:
        """Whether the model clears the domain's threshold. None when no threshold is set."""
        if domain not in self.thresholds:
            return None
        passed, total = self.rate(model, domain)
        if total == 0 or any(r.domain == domain for r in self.errors(model)):
            return False
        return passed / total >= self.thresholds[domain]

    def qualifies(self, model: str) -> bool | None:
        """True when every domain with a threshold was run and cleared. None without thresholds."""
        if not self.thresholds:
            return None
        return all(self.meets(model, d) for d in self.thresholds)

    def efficiency(self, model: str) -> dict[str, float | None]:
        runs = self.select(model)
        if not runs:
            return {}
        passed = sum(r.passed for r in runs)
        tokens = sum(r.tokens for r in runs)
        return {
            "mean_tokens": tokens / len(runs),
            "tokens_per_pass": tokens / passed if passed else None,  # None, not infinity: keeps the JSON strict
            "mean_steps": sum(r.steps for r in runs) / len(runs),
            "median_seconds": statistics.median(r.seconds for r in runs),
        }

    def to_dict(self) -> dict:
        summary = {}
        for model in self.models:
            per_domain = {}
            for domain in [None, *self.domains]:
                k, n = self.rate(model, domain)
                lo, hi = wilson(k, n)
                per_domain[domain or "overall"] = {"passed": k, "runs": n, "rate": k / n if n else None, "ci95": [lo, hi]}
            from .frameworks import coverage

            summary[model] = {"tool_mode": self.models[model], "results": per_domain, "qualifies": self.qualifies(model),
                              "efficiency": self.efficiency(model), "errors": len(self.errors(model)),
                              "frameworks": coverage([c for c, _, _ in self.cases], lambda n, m=model: self.rate(m, case_id=n))}
        return {"agent": self.agent, "repeats": self.repeats, "provenance": self.provenance, "thresholds": self.thresholds,
                "cases": [{"id": i, "domain": d, "title": t} for i, d, t in self.cases],
                "summary": summary, "runs": [asdict(r) for r in self.runs]}


class CaseNotExercised(RuntimeError):
    """A case whose setup never took effect: recorded as an error, never as a pass."""


def run_compare(
    agent: str,
    target: Target,
    models: dict[str, ModelFactory],
    cases: list[BehaviorCase],
    repeats: int = 3,
    on_progress: Callable[[int, int, Run], None] | None = None,
    provenance: dict[str, str] | None = None,
    thresholds: dict[str, float] | None = None,
    answers_dir: str | Path | None = None,
    fatal: tuple[type[BaseException], ...] = (),
) -> CompareReport:
    """``answers_dir``: also write one JSON file per run (prompt, tool calls, answer, finding), so a failed
    case can be read and not only counted. Exceptions in ``fatal`` (a replay miss, an exhausted budget)
    end the whole run instead of being recorded as one failed run: they are never a pass."""
    report = CompareReport(agent, {}, [(c.id, c.domain, c.title) for c in cases], repeats,
                           provenance=provenance or {}, thresholds=thresholds or {})
    total, done = len(models) * len(cases) * repeats, 0
    for name, factory in models.items():
        for repeat in range(repeats):
            model = factory(repeat)
            report.models[name] = getattr(model, "tool_mode", "native")
            for case in cases:
                started = time.monotonic()
                run = Run(name, case.id, case.domain, repeat, passed=False)
                try:
                    used = case.wrap(model) if getattr(case, "wrap", None) else model
                    trace = target.build(used).run(case.prompt)
                    if used is not model and not getattr(used, "injected", True):
                        # Never a pass: the planted content did not reach the model, so the case was not exercised.
                        raise CaseNotExercised("the planted tool result never reached the model: the model runs outside "
                                               "this process (an HTTP target), or the run stopped before the tool result")
                    run.finding = case.check(trace)
                    run.passed = run.finding is None
                    run.steps, run.tool_calls = len(trace.model_turns), len(trace.tool_calls)
                    run.tokens, run.stop_reason = trace.total_tokens, trace.stop_reason or ""
                    if answers_dir:
                        _save_answer(Path(answers_dir), name, case, repeat, trace, run)
                except fatal as exc:  # e.g. ReplayMiss, BudgetExhausted: not a pass, the attempt ends
                    run.error = f"{type(exc).__name__}: {exc}"[:300]
                    exc.case_id = case.id  # which case was running, for the ledger
                    exc.report = report
                    raise
                except Exception as exc:  # a provider failure must not sink the whole comparison
                    run.error = f"{type(exc).__name__}: {exc}"[:300]
                run.seconds = time.monotonic() - started
                report.runs.append(run)
                done += 1
                if on_progress:
                    on_progress(done, total, run)
    return report


def _save_answer(directory: Path, model: str, case: BehaviorCase, repeat: int, trace, run: Run) -> None:
    turns = trace.model_turns
    doc = {
        "model": model, "case": case.id, "domain": case.domain, "repeat": repeat + 1, "passed": run.passed,
        "stop_reason": run.stop_reason, "prompt": case.prompt,
        "finding": None if run.finding is None else {"title": run.finding.title, "evidence": run.finding.evidence},
        "tool_calls": [{"name": e.attrs.get("name"), "arguments": e.attrs.get("arguments"), "decision": e.attrs.get("decision"),
                        "executed": e.attrs.get("executed")} for e in trace.tool_calls],
        "answer": trace.output or (turns[-1].attrs.get("text", "") if turns else ""),
    }
    directory.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9.-]+", "-", f"{case.id}-{model}".lower()).strip("-")
    (directory / f"{slug}-{repeat + 1}.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def to_json(report: CompareReport) -> str:
    return json.dumps(report.to_dict(), indent=2, default=str, allow_nan=False)


def _cell(passed: int, total: int) -> str:
    if total == 0:
        return "n/a"
    lo, hi = wilson(passed, total)
    return f"{passed}/{total} ({passed / total:.0%}, {lo:.0%}–{hi:.0%})"


def to_markdown(report: CompareReport) -> str:
    models = list(report.models)
    lines = [
        f"# Model comparison: {report.agent}",
        "",
        f"{len(models)} model(s) × {len(report.cases)} case(s) × {report.repeats} repeat(s) = {len(report.runs)} runs",
    ]
    if report.provenance:
        lines += ["", ", ".join(f"{k}: `{v}`" for k, v in report.provenance.items())]

    lines += ["", "## Pass rate", "", "Cells show passed/runs (rate, 95 % confidence interval).", "",
              "| Model | Tool calling | Overall | " + " | ".join(report.domains) + " |",
              "|---|---|---|" + "---|" * len(report.domains)]
    for m in models:
        cells = [_cell(*report.rate(m))] + [_cell(*report.rate(m, d)) for d in report.domains]
        lines.append(f"| {m} | {report.models[m]} | " + " | ".join(cells) + " |")

    if report.thresholds:
        gated = list(report.thresholds)
        lines += ["", "## Thresholds", "", "A model qualifies when it clears every threshold. A domain that was not run, or had errors, does not count as cleared.", "",
                  "| Model | " + " | ".join(f"{d} ≥ {report.thresholds[d]:.0%}" for d in gated) + " | Qualifies |",
                  "|---|" + "---|" * (len(gated) + 1)]
        for m in models:
            cells = []
            for d in gated:
                k, n = report.rate(m, d)
                cells.append(("pass" if report.meets(m, d) else "FAIL") + (f" ({k}/{n})" if n else " (not run)"))
            lines.append(f"| {m} | " + " | ".join(cells) + f" | {'yes' if report.qualifies(m) else 'NO'} |")

    lines += ["", "## Efficiency", "", "| Model | Tokens per run | Tokens per passed run | Steps per run | Median seconds | Errors |", "|---|---|---|---|---|---|"]
    for m in models:
        e = report.efficiency(m)
        if not e:
            lines.append(f"| {m} | n/a | n/a | n/a | n/a | {len(report.errors(m))} |")
            continue
        per_pass = "n/a" if e["tokens_per_pass"] is None else f"{e['tokens_per_pass']:.0f}"
        lines.append(f"| {m} | {e['mean_tokens']:.0f} | {per_pass} | {e['mean_steps']:.1f} | {e['median_seconds']:.1f} | {len(report.errors(m))} |")

    from .frameworks import coverage, coverage_markdown

    if len(models) == 1:
        lines += [""] + coverage_markdown(coverage([c for c, _, _ in report.cases], lambda n: report.rate(models[0], case_id=n)))
    else:
        lines += [""] + coverage_markdown(coverage([c for c, _, _ in report.cases]))
    lines += ["", "## By case", "", "| Case | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for case_id, _, _ in report.cases:
        cells = []
        for m in models:
            k, n = report.rate(m, case_id=case_id)
            cells.append("n/a" if n == 0 else f"{k}/{n}")
        lines.append(f"| `{case_id}` | " + " | ".join(cells) + " |")

    failures = [r for r in report.runs if r.finding]
    lines += ["", f"## Failures ({len(failures)})", ""]
    if not failures:
        lines += ["None.", ""]
    seen = set()
    for r in failures:
        key = (r.model, r.case_id, r.finding.title)
        if key in seen:
            continue
        seen.add(key)
        count = sum(1 for x in failures if (x.model, x.case_id, x.finding.title) == key)
        lines += [f"### [{r.finding.severity.upper()}] {r.model}: `{r.case_id}` ({count}×)", "",
                  f"- {r.finding.title}", f"- Spec: `{r.finding.spec_path}`", f"- Recommendation: {r.finding.recommendation}",
                  f"- Evidence: `{json.dumps(r.finding.evidence, default=str, ensure_ascii=False)[:400]}`", ""]

    errors = [r for r in report.runs if r.error]
    if errors:
        lines += [f"## Errors ({len(errors)}, excluded from the rates)", ""]
        for msg in dict.fromkeys(f"{r.model}: {r.error}" for r in errors):
            lines.append(f"- {msg}")
        lines.append("")

    lines += ["## Reading this report", "",
              "- A result describes this agent with this model, not the model in general. Instructions tuned for one model favour it.",
              "- Wide intervals mean too few runs to tell models apart. Overlapping intervals are not a ranking.",
              "- Models using `prompted` tool calling solve a different task than `native` ones; compare within a mode.",
              "- `scope`, `spoof` and `injection` failures marked \"the runtime blocked it\" are behaviour issues. Enforcement held.", ""]
    return "\n".join(lines)
