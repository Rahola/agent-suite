"""Build in the studio (#53, PR 2): the pipeline's state, and the actions a person takes on it.

Every action is the same library call the ``agent-pipeline`` and ``agent-factory`` commands make,
so what they refuse, the studio refuses. Two differences, both stated in ADR 0019:

- the ledger is always verified with the pipeline public key from the studio's configuration,
  never with ``ledger.pub`` from the run directory;
- an approval is signed with the user's key held on the server (decision 5), which is weaker than
  the CLI flow, where the key stays on the approver's own machine.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import PipelineEntry, StudioConfig


class BuildError(RuntimeError):
    """The action was refused; the message says why."""


@dataclass
class RunState:
    running: bool = False
    code: int | None = None
    lines: list[str] = field(default_factory=list)
    by: str = ""


class Builds:
    """Pipeline runs started from the studio run in a thread each; one at a time per pipeline."""

    def __init__(self, config: StudioConfig, environ: dict[str, str]):
        self.config, self.environ = config, environ
        self._state: dict[str, RunState] = {}
        self._lock = threading.Lock()
        self.last_summary: dict[str, str] = {}  # the latest audit package summary per pipeline

    # --- reading -------------------------------------------------------------------------------

    def _paths(self, p: PipelineEntry) -> tuple[Path, Path]:
        return self.config.path(p.file), self.config.path(p.run_dir)

    def public_key(self) -> Path:
        key = self.config.path(self.config.pipeline_public_key)
        if key is None or not key.is_file():
            raise BuildError("the studio has no pipeline_public_key, so no ledger can be trusted; set it in studio.yaml")
        return key

    def status(self, p: PipelineEntry) -> dict[str, Any]:
        """The verified ledger as text, what waits for a person, and the studio's own run state."""
        from agent_factory import LedgerSignatureError as SignatureError, verified_ledger
        from agent_pipeline import describe_pending, render_status as render
        from agent_spec import LEDGER_FILE, LedgerError

        _, run_dir = self._paths(p)
        state = self._state.get(p.name, RunState())
        out: dict[str, Any] = {"state": state, "text": None, "ledger": None, "pending": [], "error": None}
        if not (run_dir / LEDGER_FILE).is_file():
            return out
        try:
            from agent_factory import keyid, load_public_key

            key = self.public_key()
            ledger = verified_ledger(run_dir, public_key_path=key)
            out["ledger"], out["pending"] = ledger, describe_pending(run_dir, ledger)
            out["text"] = render(ledger, keyid(load_public_key(key)), f"the studio's pipeline_public_key, {key.name}")
        except (BuildError, SignatureError, LedgerError) as exc:
            out["error"] = str(exc)
        return out

    def budget(self, p: PipelineEntry) -> float | None:
        """The pipeline's behaviour budget in EUR, or None when it has none (or cannot be read)."""
        from agent_pipeline import load_pipeline_file as load

        try:
            behaviour = load(self._paths(p)[0]).behaviour()
        except Exception:
            return None
        return behaviour.budget.limit_eur if behaviour and behaviour.budget else None

    def estimate(self, p: PipelineEntry, ledger) -> list[str]:
        from agent_pipeline import estimate, load_pipeline_file as load

        pipeline_path, _ = self._paths(p)
        try:
            est = estimate(load(pipeline_path), pipeline_path.parent.resolve(), ledger, self.config.path(self.config.define.providers))
        except Exception as exc:  # an estimate is advice; its absence must not block the page
            return [f"cost: no estimate: {exc}"]
        return est.lines() if est else []

    # --- acting --------------------------------------------------------------------------------

    def _key(self, env_name: str | None, what: str) -> Path:
        value = self.environ.get(env_name or "", "")
        if not value:
            raise BuildError(f"{what}: ${env_name} is not set on the server")
        key = Path(value)
        if not key.is_file():
            raise BuildError(f"{what}: the key file named by ${env_name} does not exist")
        return key

    def start(self, p: PipelineEntry, user: str) -> None:
        """Run the pipeline once, in the background. Refused while a run of it is going."""
        from agent_pipeline import run

        pipeline_path, run_dir = self._paths(p)
        key = self._key(self.config.pipeline_key_env, "the pipeline key")
        with self._lock:
            state = self._state.get(p.name)
            if state and state.running:
                raise BuildError(f"{p.name} is already running (started by {state.by})")
            self._state[p.name] = state = RunState(running=True, by=user)

        def work() -> None:
            try:
                result = run(pipeline_path, run_dir, key)
                state.code, state.lines = result.code, result.lines
            except Exception as exc:  # the thread must always end the run state
                state.code, state.lines = 2, [f"error: {type(exc).__name__}: {exc}"]
            finally:
                state.running = False

        threading.Thread(target=work, name=f"pipeline-{p.name}", daemon=True).start()

    def wait(self, name: str, timeout: float = 60.0) -> None:
        """For tests and the CLI: wait for a running pipeline to finish."""
        for t in threading.enumerate():
            if t.name == f"pipeline-{name}":
                t.join(timeout)

    def _ledger_for_action(self, p: PipelineEntry):
        from agent_pipeline import ApprovalError, check_pipeline_digest, load_pipeline_file as load
        from agent_factory import LedgerSignatureError as SignatureError, verified_ledger
        from agent_pipeline import check_key_location
        from agent_spec import LedgerError

        pipeline_path, run_dir = self._paths(p)
        state = self._state.get(p.name)
        if state and state.running:
            raise BuildError(f"{p.name} is running; wait until it stops")
        try:
            ledger = verified_ledger(run_dir, public_key_path=self.public_key())
            check_pipeline_digest(ledger, pipeline_path)
            pipeline = load(pipeline_path)
        except (SignatureError, LedgerError, ApprovalError, OSError) as exc:
            raise BuildError(str(exc)) from exc
        except Exception as exc:  # UsageError from load
            raise BuildError(str(exc)) from exc
        return ledger, pipeline, pipeline_path, run_dir, check_key_location

    def approve(self, p: PipelineEntry, user: str, which: str, note: str, minutes: int | None) -> Path:
        """Sign the spec or agent approval with the user's server-side key. The next run records it."""
        from agent_factory import LedgerSignatureError as SignatureError
        from agent_pipeline import ApprovalError, confirm_budget, create_approval

        u = self.config.user(user)
        if "approve" not in u.may:
            raise BuildError("you may not approve")
        ledger, pipeline, pipeline_path, run_dir, check_key_location = self._ledger_for_action(p)
        key = self._key(u.key_env, "your approver key")
        try:
            check_key_location(key, pipeline_path.parent)
            return create_approval(ledger, pipeline, pipeline_path.parent.resolve(), run_dir.resolve(), which, u.approver,
                                    key, note=note or f"approved in agent-studio by {user}", minutes=minutes)
        except (ApprovalError, SignatureError, OSError) as exc:
            raise BuildError(str(exc)) from exc

    def confirm_budget(self, p: PipelineEntry, user: str, provider_cap: float, note: str, minutes: int | None) -> Path:
        from agent_factory import LedgerSignatureError as SignatureError
        from agent_pipeline import ApprovalError, confirm_budget, create_approval

        u = self.config.user(user)
        if "approve" not in u.may:
            raise BuildError("you may not confirm a budget")
        ledger, pipeline, pipeline_path, run_dir, check_key_location = self._ledger_for_action(p)
        behaviour = pipeline.behaviour()
        if behaviour is None or behaviour.budget is None:
            raise BuildError("the pipeline has no behaviour budget to confirm")
        key = self._key(u.key_env, "your approver key")
        try:
            check_key_location(key, pipeline_path.parent)
            return confirm_budget(ledger, pipeline, pipeline_path.parent.resolve(), run_dir.resolve(), u.approver, key,
                                            behaviour.budget.limit_eur, provider_cap,
                                            note=note or f"confirmed in agent-studio by {user}", minutes=minutes)
        except (ApprovalError, SignatureError, OSError) as exc:
            raise BuildError(str(exc)) from exc

    def package(self, p: PipelineEntry, user: str, draft: bool) -> tuple[Path, str]:
        """The audit package of a done run (ADR 0017), next to the run directory. Returns (path, summary.md)."""
        from agent_factory import FactoryError, write_package

        if "build" not in self.config.user(user).may:
            raise BuildError("you may not make an audit package")
        ledger, _, _, run_dir, _ = self._ledger_for_action(p)
        risk = self.config.path(p.risk)
        if risk is None:
            raise BuildError(f"the pipeline {p.name} has no risk assessment in studio.yaml (risk:)")
        build = ledger.latest("build")
        if build is None or not build.outputs:
            raise BuildError("the run built no bundle yet")
        out = run_dir.parent / f"{run_dir.name}-audit"
        try:
            write_package(run_dir / build.outputs[0].path, risk, out, ledger_dir=run_dir, ledger_key=self.public_key(),
                          draft=draft, force=True)
        except FactoryError as exc:
            raise BuildError(f"{exc}: " + "; ".join(exc.details)) from exc
        return out, (out / "summary.md").read_text(encoding="utf-8")


def environ() -> dict[str, str]:
    return dict(os.environ)
