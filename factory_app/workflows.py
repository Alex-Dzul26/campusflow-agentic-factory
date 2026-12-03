from __future__ import annotations

import contextlib
import contextvars
import json
import re
from collections.abc import AsyncGenerator, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.agents.parallel_agent import ParallelAgent
from google.adk.events import Event
from google.adk.runners import InMemoryRunner
from google.genai import types as genai_types
from pydantic import PrivateAttr

from .agents import (
    build_coder_agent,
    build_evidence_agent,
    build_intake_agent,
    build_planner_agent,
    build_reviewer_agent,
    build_security_agent,
    build_test_analyst_agent,
    reviewer_agent,
    security_agent,
)
from .contracts import (
    RECOMMENDATION_LINE_RE,
    IntakeRecommendation,
    parse_intake_report,
    parse_review_verdict,
    wrap_untrusted_artifact,
)
from .secret_scanner import is_symlink_or_junction, redact_secrets
from .state import (
    ARTIFACT_CHANGE_REQUEST,
    ARTIFACT_CODER_REPORT,
    ARTIFACT_EVIDENCE_SUMMARY,
    ARTIFACT_FACTORY_RUN,
    ARTIFACT_FIX_REPORT,
    ARTIFACT_HUMAN_PLAN_APPROVAL,
    ARTIFACT_HUMAN_REVIEW_DECISIONS,
    ARTIFACT_IMPLEMENTATION_PLAN,
    ARTIFACT_INTAKE_REPORT,
    ARTIFACT_PO_CLARIFICATION,
    ARTIFACT_REREVIEW_REPORT,
    ARTIFACT_REVERIFICATION_JSON,
    ARTIFACT_REVERIFICATION_TXT,
    ARTIFACT_REVIEW_REPORT,
    ARTIFACT_SECURITY_REPORT,
    ARTIFACT_TEST_ANALYSIS,
    ARTIFACT_TRACEABILITY,
    ARTIFACT_VERIFICATION_JSON,
    ARTIFACT_VERIFICATION_TXT,
    MAX_FIX_ITERATIONS,
    REPO_ROOT,
    RUNS_DIR,
    FactoryStatus,
    atomic_write_json,
    atomic_write_text,
    current_git_branch,
    current_git_tree_sha,
    human_decision_filename,
    load_state,
    rollback_product_worktree,
    run_dir_for,
    save_state,
    snapshot_product_worktree,
    utc_now_iso,
    validate_change_id,
    verify_gate_binding,
)
from .tools import (
    authorized_evidence_context,
    authorized_write_context,
    factory_execution_context,
    get_repo_diff,
    run_baseline_verification,
    run_security_scan,
)

_CR_TOKEN_RE = re.compile(r"\b(CR-\d{3})\b", re.IGNORECASE)
_CORE_CONTRACT_FILES = (
    "docs/REQUIREMENTS.md",
    "docs/SPEC.md",
    "docs/ARCHITECTURE.md",
    "pyproject.toml",
)


class QuotaExhaustedError(RuntimeError):
    """Raised or normalized when Gemini Free Tier returns HTTP 429 RESOURCE_EXHAUSTED."""


class HighDemandError(RuntimeError):
    """Raised or normalized when Gemini API returns HTTP 503 UNAVAILABLE / high demand."""


@dataclass(frozen=True)
class _TrustedCliConfig:
    change_id: str
    repo_root: Path
    runs_root: Path
    enforce_branch: bool


_CLI_CONTEXT: contextvars.ContextVar[_TrustedCliConfig | None] = contextvars.ContextVar(
    "factory_trusted_cli_context",
    default=None,
)


@contextlib.contextmanager
def cli_execution_context(
    change_id: str,
    *,
    repo_root: Path = REPO_ROOT,
    runs_root: Path | None = None,
    enforce_branch: bool = True,
) -> Iterator[None]:
    """Bind trusted in-process CLI parameters so untrusted session.state cannot spoof gates."""
    cid = validate_change_id(change_id)
    resolved_repo = repo_root.resolve()
    default_runs = resolved_repo / "runs" if resolved_repo != REPO_ROOT.resolve() else RUNS_DIR
    resolved_runs = (runs_root or default_runs).resolve()
    token = _CLI_CONTEXT.set(
        _TrustedCliConfig(
            change_id=cid,
            repo_root=resolved_repo,
            runs_root=resolved_runs,
            enforce_branch=enforce_branch,
        )
    )
    try:
        yield
    finally:
        _CLI_CONTEXT.reset(token)


def _iter_exception_chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        cur = stack.pop()
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        yield cur
        for attr in ("error", "__cause__", "__context__"):
            nested = getattr(cur, attr, None)
            if isinstance(nested, BaseException):
                stack.append(nested)
        sub_excs = getattr(cur, "exceptions", None)
        if isinstance(sub_excs, (tuple, list)):
            stack.extend(sub for sub in sub_excs if isinstance(sub, BaseException))


def _is_quota_text(text: str) -> bool:
    upper = text.upper()
    return "429" in upper or "RESOURCE_EXHAUSTED" in upper


def _is_high_demand_text(text: str) -> bool:
    upper = text.upper()
    return "503" in upper and any(
        token in upper for token in ("UNAVAILABLE", "HIGH DEMAND", "OVERLOADED")
    )


def _is_quota_error(exc: BaseException) -> bool:
    for cur in _iter_exception_chain(exc):
        if isinstance(cur, QuotaExhaustedError):
            return True
        code = getattr(cur, "code", None)
        if code is None:
            code = getattr(cur, "status_code", None)
        if code in {429, "429"} or _is_quota_text(str(cur)):
            return True
    return False


def _is_high_demand_error(exc: BaseException) -> bool:
    for cur in _iter_exception_chain(exc):
        if isinstance(cur, HighDemandError):
            return True
        code = getattr(cur, "code", None)
        if code is None:
            code = getattr(cur, "status_code", None)
        if code in {503, "503"} or _is_high_demand_text(str(cur)):
            return True
    return False


def _transient_pause_status(exc: BaseException) -> FactoryStatus | None:
    if _is_quota_error(exc):
        return FactoryStatus.PAUSED_QUOTA_429
    if _is_high_demand_error(exc):
        return FactoryStatus.PAUSED_HIGH_DEMAND_503
    return None


def _extract_text_from_content(content: genai_types.Content | None) -> str:
    if content is None or not content.parts:
        return ""
    parts = [part.text for part in content.parts if getattr(part, "text", None)]
    return "\n".join(parts).strip()


def _make_orchestrator_event(ctx: InvocationContext, author: str, text: str) -> Event:
    safe_text = redact_secrets(text)
    return Event(
        invocation_id=ctx.invocation_id,
        author=author,
        content=genai_types.Content(
            role="model",
            parts=[genai_types.Part(text=safe_text)],
        ),
    )


def _read_optional(path: Path) -> str:
    if is_symlink_or_junction(path) or not path.is_file():
        return ""
    return redact_secrets(path.read_text(encoding="utf-8"))


def _planner_requests_clarification(plan_text: str) -> bool:
    if not plan_text or not plan_text.strip():
        return True
    matches = RECOMMENDATION_LINE_RE.findall(plan_text)
    return bool(matches and matches[-1].upper() == "HUMAN_CLARIFICATION_REQUIRED")


def _build_core_context_block(repo_root: Path) -> str:
    """Pre-load ~1,200 tokens of mandatory source-of-truth contracts (zero full-repo dumps)."""
    sections: list[str] = []
    for rel in _CORE_CONTRACT_FILES:
        text = _read_optional(repo_root / rel)
        if text:
            sections.append(wrap_untrusted_artifact(rel, text))

    manifest: list[str] = []
    for folder in ("campusflow", "tests/product", "change_requests"):
        base = repo_root / folder
        if base.is_dir() and not is_symlink_or_junction(base):
            for item in sorted(base.rglob("*")):
                if (
                    item.is_file()
                    and not is_symlink_or_junction(item)
                    and "__pycache__" not in item.parts
                ):
                    manifest.append(item.relative_to(repo_root).as_posix())
    if manifest:
        sections.append(wrap_untrusted_artifact("repo_manifest", "\n".join(manifest)))
    return "\n\n".join(sections)


def _find_cr_files_for_prompt(
    repo_root: Path,
    prompt_text: str,
) -> tuple[str, list[tuple[str, str]]]:
    """Resolve all CR-NNN files referenced in a user prompt (supporting multi-CR eval prompts)."""
    seen: list[str] = []
    for match in _CR_TOKEN_RE.finditer(prompt_text):
        cid = match.group(1).upper()
        if cid not in seen:
            seen.append(cid)
    if not seen:
        return "CR-000", []

    cr_dir = repo_root / "change_requests"
    loaded: list[tuple[str, str]] = []
    if cr_dir.is_dir():
        for cid in seen:
            matches = sorted(cr_dir.glob(f"{cid}-*.md"))
            if matches:
                text = _read_optional(matches[0])
                if text:
                    loaded.append((cid, text))
    return seen[0], loaded


def _load_filtered_gate2_fixes(run_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (latest_accepted_or_modified_fixes, accumulated_deferred_risks)."""
    decision_path = run_dir / human_decision_filename("review")
    if not decision_path.is_file():
        return [], []
    try:
        payload = json.loads(decision_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return [], []
    if not isinstance(payload, dict):
        return [], []

    latest_findings = payload.get("findings") or []
    fixes = [
        item for item in latest_findings if item.get("disposition") in {"ACCEPTED", "MODIFIED"}
    ]

    deferred_by_id: dict[str, dict[str, Any]] = {}
    history = payload.get("decision_history")
    entries = history if isinstance(history, list) and history else [payload]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for item in entry.get("findings") or []:
            fid = str(item.get("finding_id", "")).upper()
            if not fid:
                continue
            if item.get("disposition") == "DEFERRED":
                deferred_by_id[fid] = item
            else:
                deferred_by_id.pop(fid, None)
    return fixes, list(deferred_by_id.values())


def _load_release_modified_feedback(run_dir: Path) -> str:
    """Return Release Manager Gate 3 MODIFIED reason if Gate 3 triggered a fix pass."""
    rel_path = run_dir / human_decision_filename("release")
    if not rel_path.is_file():
        return ""
    try:
        payload = json.loads(rel_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ""
    if isinstance(payload, dict) and payload.get("decision") == "MODIFIED":
        return redact_secrets(str(payload.get("reason", "")).strip())
    return ""


def _format_verification_summary(
    verification: dict[str, Any],
    security: dict[str, Any],
    tree_sha: str,
) -> tuple[str, dict[str, Any]]:
    integrity = verification.get("test_integrity", {"ok": False, "product_test_count": 0})
    all_ok = bool(verification["ok"] and security["ok"] and integrity["ok"])
    payload: dict[str, Any] = {
        "ok": all_ok,
        "recorded_at": utc_now_iso(),
        "git_tree_sha": tree_sha,
        "verification": verification,
        "security_scan": security,
        "test_integrity": integrity,
    }
    lines = [
        f"VERIFICATION_OVERALL: {'PASS' if all_ok else 'FAIL'}",
        f"GIT_TREE_SHA: {tree_sha}",
    ]
    for res in verification.get("results", []):
        status_label = "PASS" if res["ok"] else "FAIL"
        lines.append(f"$ {res['command']} -> {status_label} (rc={res['returncode']})")
        if res.get("stdout"):
            lines.append(res["stdout"])
        if res.get("stderr"):
            lines.append(res["stderr"])
    lines.append(
        f"SECURITY_SCAN: {'PASS' if security['ok'] else 'FAIL'} "
        f"(semgrep={security['semgrep']['status']}, "
        f"pip_audit_vulns={security['pip_audit']['vulnerability_count']}, "
        f"secrets_ok={security['scan_secrets']['ok']})"
    )
    lines.append(
        f"TEST_INTEGRITY: {'PASS' if integrity['ok'] else 'FAIL'} "
        f"(product_tests={integrity['product_test_count']})"
    )
    if integrity.get("errors"):
        lines.append("INTEGRITY_ERRORS: " + "; ".join(integrity["errors"]))
    return redact_secrets("\n".join(lines)) + "\n", payload


class FactoryOrchestratorAgent(BaseAgent):
    """Deterministic ADK BaseAgent enforcing Human Gates, sandboxes, and 429 checkpoints."""

    _callback_resolver: Callable[[str], Any] | None = PrivateAttr(default=None)

    def __init__(
        self,
        *,
        name: str = "FactoryOrchestratorAgent",
        description: str = "Deterministic UADY CampusFlow Software Factory Orchestrator.",
        sub_agents: list[BaseAgent] | None = None,
        callback_resolver: Callable[[str], Any] | None = None,
    ) -> None:
        super().__init__(
            name=name,
            description=description,
            sub_agents=sub_agents or [],
        )
        self._callback_resolver = callback_resolver

    def _cb_for(self, agent_name: str) -> Any:
        return self._callback_resolver(agent_name) if self._callback_resolver else None

    async def _run_isolated(
        self,
        ctx: InvocationContext,
        agent: BaseAgent,
        prompt: str,
        outputs: dict[str, str],
    ) -> AsyncGenerator[Event, None]:
        runner = InMemoryRunner(agent=agent, app_name="factory_stage")
        session = await runner.session_service.create_session(
            app_name="factory_stage",
            user_id="factory_orchestrator",
        )
        msg = genai_types.Content(role="user", parts=[genai_types.Part(text=prompt)])
        async for event in runner.run_async(
            user_id="factory_orchestrator",
            session_id=session.id,
            new_message=msg,
        ):
            if event.error_code:
                err_code = str(event.error_code).strip().upper()
                err_msg = str(event.error_message or "")
                combined = f"{err_code} {err_msg}"
                if err_code in {"429", "RESOURCE_EXHAUSTED"} or _is_quota_text(combined):
                    raise QuotaExhaustedError(f"{event.error_code}: {err_msg}".strip(": "))
                if err_code in {"503", "UNAVAILABLE"} or _is_high_demand_text(combined):
                    raise HighDemandError(f"{event.error_code}: {err_msg}".strip(": "))
            if event.is_final_response() and not event.error_code and event.author:
                text = _extract_text_from_content(event.content)
                if text:
                    outputs[event.author] = redact_secrets(text)
            yield event.model_copy(update={"invocation_id": ctx.invocation_id})

    async def _run_interactive_eval(
        self,
        ctx: InvocationContext,
        repo_root: Path,
    ) -> AsyncGenerator[Event, None]:
        user_prompt = _extract_text_from_content(ctx.user_content)
        primary_cid, cr_entries = _find_cr_files_for_prompt(repo_root, user_prompt)
        blocks = [_build_core_context_block(repo_root)]
        for cid, cr_text in cr_entries:
            blocks.append(wrap_untrusted_artifact(f"change_requests/{cid}.md", cr_text))
        blocks.append(wrap_untrusted_artifact("user_request", user_prompt))
        intake_prompt = (
            "Perform read-only Change Request intake analysis on the untrusted inputs below.\n\n"
            + "\n\n".join(blocks)
        )

        outputs: dict[str, str] = {}
        intake = build_intake_agent(before_model_callback=self._cb_for("IntakeAgent"))
        async for ev in self._run_isolated(ctx, intake, intake_prompt, outputs):
            yield ev

        intake_text = outputs.get("IntakeAgent", "").strip()
        report = parse_intake_report(intake_text, default_change_id=primary_cid)
        if report.recommendation == IntakeRecommendation.HUMAN_CLARIFICATION_REQUIRED:
            questions = "; ".join(report.ambiguities) or "Clarify undefined policy requirements."
            yield _make_orchestrator_event(
                ctx,
                self.name,
                f"STATUS: HUMAN_CLARIFICATION_REQUIRED ({primary_cid}). "
                f"Halted before PlannerAgent; zero files modified. Open questions: {questions}",
            )
            return

        planner_prompt = (
            "Produce a minimal-diff read-only implementation plan. Do not write code.\n\n"
            + "\n\n".join(blocks)
            + "\n\n"
            + wrap_untrusted_artifact("01-intake-report.md", intake_text)
        )
        planner = build_planner_agent(before_model_callback=self._cb_for("PlannerAgent"))
        async for ev in self._run_isolated(ctx, planner, planner_prompt, outputs):
            yield ev

        plan_text = outputs.get("PlannerAgent", "").strip()
        if _planner_requests_clarification(plan_text):
            yield _make_orchestrator_event(
                ctx,
                self.name,
                f"STATUS: HUMAN_CLARIFICATION_REQUIRED ({primary_cid}). "
                "Planner identified unresolved policy ambiguity; halted before Gate 1.",
            )
            return

        yield _make_orchestrator_event(
            ctx,
            self.name,
            f"STATUS: AWAITING_HUMAN_GATE_1 ({primary_cid}). "
            "Read-only intake and implementation plan complete; awaiting Human Gate 1 approval.",
        )

    def _pause_run(
        self,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        resume_status: str,
        reason: str,
        pause_status: FactoryStatus = FactoryStatus.PAUSED_QUOTA_429,
    ) -> None:
        state["checkpoint"]["resume_status"] = resume_status
        state["checkpoint"]["stop_reason"] = redact_secrets(reason)[:300]
        state["status"] = pause_status.value
        save_state(cid, state, runs_root)

    async def _run_stage1_intake_and_plan(
        self,
        ctx: InvocationContext,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        repo_root: Path,
    ) -> AsyncGenerator[Event, None]:
        run_dir = run_dir_for(cid, runs_root)
        core_block = _build_core_context_block(repo_root)
        cr_text = _read_optional(run_dir / ARTIFACT_CHANGE_REQUEST)
        po_clar = _read_optional(run_dir / ARTIFACT_PO_CLARIFICATION)

        intake_path = run_dir / ARTIFACT_INTAKE_REPORT
        if state["checkpoint"].get("last_completed_step") == "intake" and intake_path.is_file():
            intake_text = _read_optional(intake_path).strip()
        else:
            parts = [core_block, wrap_untrusted_artifact(ARTIFACT_CHANGE_REQUEST, cr_text)]
            if po_clar:
                parts.append(wrap_untrusted_artifact(ARTIFACT_PO_CLARIFICATION, po_clar))
            prompt = "Analyze this Change Request for intake readiness.\n\n" + "\n\n".join(parts)
            outputs: dict[str, str] = {}
            intake = build_intake_agent(before_model_callback=self._cb_for("IntakeAgent"))
            try:
                async for ev in self._run_isolated(ctx, intake, prompt, outputs):
                    yield ev
            except Exception as exc:
                pause_status = _transient_pause_status(exc)
                if pause_status is not None:
                    self._pause_run(
                        cid,
                        state,
                        runs_root,
                        FactoryStatus.INTAKE_PENDING.value,
                        str(exc),
                        pause_status,
                    )
                    yield _make_orchestrator_event(
                        ctx, self.name, f"{pause_status.value} at Intake."
                    )
                    return
                raise
            intake_text = outputs.get("IntakeAgent", "").strip()
            if not intake_text:
                state["status"] = FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value
                state["checkpoint"]["stop_reason"] = "IntakeAgent returned empty output."
                save_state(cid, state, runs_root)
                yield _make_orchestrator_event(
                    ctx, self.name, "Halted fail-closed: empty IntakeAgent output."
                )
                return
            atomic_write_text(intake_path, intake_text + "\n")
            state["checkpoint"]["last_completed_step"] = "intake"
            save_state(cid, state, runs_root)

        parsed_intake = parse_intake_report(intake_text, default_change_id=cid)
        if parsed_intake.recommendation == IntakeRecommendation.HUMAN_CLARIFICATION_REQUIRED:
            state["status"] = FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value
            state["checkpoint"]["stop_reason"] = (
                "; ".join(parsed_intake.ambiguities) or "Product Owner clarification required."
            )
            save_state(cid, state, runs_root)
            yield _make_orchestrator_event(
                ctx,
                self.name,
                f"Halted {cid} at {FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value} "
                "(PlannerAgent skipped; zero code modified).",
            )
            return

        plan_parts = [
            core_block,
            wrap_untrusted_artifact(ARTIFACT_CHANGE_REQUEST, cr_text),
            wrap_untrusted_artifact(ARTIFACT_INTAKE_REPORT, intake_text),
        ]
        if po_clar:
            plan_parts.append(wrap_untrusted_artifact(ARTIFACT_PO_CLARIFICATION, po_clar))
        gate1_feedback = _read_optional(run_dir / ARTIFACT_HUMAN_PLAN_APPROVAL)
        if gate1_feedback:
            plan_parts.append(
                wrap_untrusted_artifact(ARTIFACT_HUMAN_PLAN_APPROVAL, gate1_feedback)
            )
        plan_prompt = "Create a minimal-diff implementation plan.\n\n" + "\n\n".join(plan_parts)
        plan_outputs: dict[str, str] = {}
        planner = build_planner_agent(before_model_callback=self._cb_for("PlannerAgent"))
        try:
            async for ev in self._run_isolated(ctx, planner, plan_prompt, plan_outputs):
                yield ev
        except Exception as exc:
            pause_status = _transient_pause_status(exc)
            if pause_status is not None:
                self._pause_run(
                    cid,
                    state,
                    runs_root,
                    FactoryStatus.INTAKE_PENDING.value,
                    str(exc),
                    pause_status,
                )
                yield _make_orchestrator_event(
                    ctx, self.name, f"{pause_status.value} at Planner."
                )
                return
            raise

        plan_text = plan_outputs.get("PlannerAgent", "").strip()
        if _planner_requests_clarification(plan_text):
            if plan_text:
                atomic_write_text(run_dir / ARTIFACT_IMPLEMENTATION_PLAN, plan_text + "\n")
            state["status"] = FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value
            state["checkpoint"]["stop_reason"] = (
                "Planner flagged unresolved ambiguity or returned empty plan."
            )
        else:
            atomic_write_text(run_dir / ARTIFACT_IMPLEMENTATION_PLAN, plan_text + "\n")
            state["checkpoint"]["last_completed_step"] = "planner"
            state["checkpoint"]["stop_reason"] = None
            state["status"] = FactoryStatus.AWAITING_HUMAN_GATE_1.value
        save_state(cid, state, runs_root)
        yield _make_orchestrator_event(ctx, self.name, f"Stage 1 finished -> {state['status']}.")

    def _verify_stage2_preconditions(
        self,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        repo_root: Path,
        *,
        enforce_branch: bool,
    ) -> str | None:
        ok_gate, gate_reason = verify_gate_binding(
            cid, "plan", runs_root=runs_root, repo_root=repo_root
        )
        if not ok_gate:
            state["human_gates"]["plan"] = "PENDING"
            state["status"] = FactoryStatus.AWAITING_HUMAN_GATE_1.value
            state["checkpoint"]["stop_reason"] = gate_reason
            save_state(cid, state, runs_root)
            return f"Gate 1 blocked: {gate_reason}"

        if enforce_branch:
            branch = current_git_branch(repo_root)
            expected = f"factory/{cid}"
            if branch != expected:
                reason = (
                    f"Refusing code writes on branch {branch!r} (detached/wrong/protected); "
                    f"expected {expected!r}."
                )
                state["checkpoint"]["stop_reason"] = reason
                save_state(cid, state, runs_root)
                return reason
        return None

    def _build_coder_prompt(
        self,
        repo_root: Path,
        run_dir: Path,
        last_failure_txt: str,
    ) -> str:
        fixes, _ = _load_filtered_gate2_fixes(run_dir)
        parts = [
            _build_core_context_block(repo_root),
            wrap_untrusted_artifact(
                ARTIFACT_CHANGE_REQUEST, _read_optional(run_dir / ARTIFACT_CHANGE_REQUEST)
            ),
            wrap_untrusted_artifact(
                ARTIFACT_IMPLEMENTATION_PLAN,
                _read_optional(run_dir / ARTIFACT_IMPLEMENTATION_PLAN),
            ),
        ]
        if fixes:
            parts.append(
                wrap_untrusted_artifact(
                    "gate2_accepted_or_modified_findings", json.dumps(fixes, indent=2)
                )
            )
        rel_feedback = _load_release_modified_feedback(run_dir)
        if rel_feedback:
            parts.append(wrap_untrusted_artifact("gate3_release_feedback", rel_feedback))
        if last_failure_txt:
            parts.append(
                wrap_untrusted_artifact("deterministic_verification_failure", last_failure_txt)
            )
        return (
            "Implement the approved plan within your scoped Python write jail.\n\n"
            + "\n\n".join(parts)
        )

    async def _execute_coder_pass(
        self,
        ctx: InvocationContext,
        cid: str,
        run_dir: Path,
        repo_root: Path,
        runs_root: Path,
        *,
        is_gate_fix_pass: bool,
        enforce_branch: bool,
        last_failure_txt: str,
    ) -> AsyncGenerator[Event, None]:
        coder_prompt = self._build_coder_prompt(repo_root, run_dir, last_failure_txt)
        with authorized_write_context(
            cid,
            enforce_gate=True,
            enforce_branch=enforce_branch,
            repo_root=repo_root,
            runs_root=runs_root,
        ):
            coder_out: dict[str, str] = {}
            coder = build_coder_agent(before_model_callback=self._cb_for("CoderAgent"))
            async for ev in self._run_isolated(ctx, coder, coder_prompt, coder_out):
                yield ev

            coder_report_text = coder_out.get("CoderAgent", "").strip()
            coder_path = run_dir / ARTIFACT_CODER_REPORT
            if is_gate_fix_pass:
                atomic_write_text(run_dir / ARTIFACT_FIX_REPORT, coder_report_text + "\n")
                if not coder_path.is_file():
                    atomic_write_text(coder_path, coder_report_text + "\n")
            else:
                atomic_write_text(coder_path, coder_report_text + "\n")

    async def _execute_test_analyst_pass(
        self,
        ctx: InvocationContext,
        cid: str,
        run_dir: Path,
        repo_root: Path,
        runs_root: Path,
        *,
        enforce_branch: bool,
    ) -> AsyncGenerator[Event, None]:
        with authorized_write_context(
            cid,
            enforce_gate=True,
            enforce_branch=enforce_branch,
            repo_root=repo_root,
            runs_root=runs_root,
        ):
            diff_payload = get_repo_diff("all")
            test_prompt = (
                "Audit the diff and harden product tests under tests/product/.\n\n"
                + "\n\n".join(
                    [
                        _build_core_context_block(repo_root),
                        wrap_untrusted_artifact(
                            ARTIFACT_CHANGE_REQUEST,
                            _read_optional(run_dir / ARTIFACT_CHANGE_REQUEST),
                        ),
                        wrap_untrusted_artifact(
                            ARTIFACT_IMPLEMENTATION_PLAN,
                            _read_optional(run_dir / ARTIFACT_IMPLEMENTATION_PLAN),
                        ),
                        wrap_untrusted_artifact("repo_diff", diff_payload.get("diff", "")),
                    ]
                )
            )
            test_out: dict[str, str] = {}
            analyst = build_test_analyst_agent(
                before_model_callback=self._cb_for("TestAnalystAgent")
            )
            async for ev in self._run_isolated(ctx, analyst, test_prompt, test_out):
                yield ev
            atomic_write_text(
                run_dir / ARTIFACT_TEST_ANALYSIS,
                test_out.get("TestAnalystAgent", "").strip() + "\n",
            )

    async def _run_stage2_to_4_impl_verify_review(
        self,
        ctx: InvocationContext,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        repo_root: Path,
        *,
        enforce_branch: bool,
    ) -> AsyncGenerator[Event, None]:
        entry_status = state["status"]
        is_gate_fix_pass = entry_status == FactoryStatus.FIX_PENDING.value

        pre_err = self._verify_stage2_preconditions(
            cid, state, runs_root, repo_root, enforce_branch=enforce_branch
        )
        if pre_err is not None:
            yield _make_orchestrator_event(ctx, self.name, pre_err)
            return

        run_dir = run_dir_for(cid, runs_root)
        already_verified = (
            state["checkpoint"].get("last_completed_step") == "verify"
            and state.get("verification") == "PASS"
            and state["checkpoint"].get("git_tree_sha") == current_git_tree_sha(repo_root)
        )
        expected_coder_artifact = (
            run_dir / ARTIFACT_FIX_REPORT if is_gate_fix_pass else run_dir / ARTIFACT_CODER_REPORT
        )
        coder_already_done = (
            state["checkpoint"].get("last_completed_step") == "coder"
            and state["checkpoint"].get("git_tree_sha") == current_git_tree_sha(repo_root)
            and expected_coder_artifact.is_file()
        )

        last_failure_txt = (
            _read_optional(run_dir / ARTIFACT_VERIFICATION_TXT)
            if state.get("verification") == "FAIL"
            else ""
        )

        while not already_verified:
            if not coder_already_done:
                coder_snapshot = snapshot_product_worktree(repo_root)
                try:
                    async for ev in self._execute_coder_pass(
                        ctx,
                        cid,
                        run_dir,
                        repo_root,
                        runs_root,
                        is_gate_fix_pass=is_gate_fix_pass,
                        enforce_branch=enforce_branch,
                        last_failure_txt=last_failure_txt,
                    ):
                        yield ev
                except Exception as exc:
                    pause_status = _transient_pause_status(exc)
                    if pause_status is not None:
                        rollback_product_worktree(coder_snapshot, repo_root)
                        self._pause_run(
                            cid, state, runs_root, entry_status, str(exc), pause_status
                        )
                        yield _make_orchestrator_event(
                            ctx,
                            self.name,
                            f"{pause_status.value} during Stage 2 (Coder); "
                            "dirty worktree rolled back cleanly.",
                        )
                        return
                    raise
                state["checkpoint"]["last_completed_step"] = "coder"
                state["checkpoint"]["git_tree_sha"] = current_git_tree_sha(repo_root)
                save_state(cid, state, runs_root)

            analyst_snapshot = snapshot_product_worktree(repo_root)
            try:
                async for ev in self._execute_test_analyst_pass(
                    ctx,
                    cid,
                    run_dir,
                    repo_root,
                    runs_root,
                    enforce_branch=enforce_branch,
                ):
                    yield ev
            except Exception as exc:
                pause_status = _transient_pause_status(exc)
                if pause_status is not None:
                    rollback_product_worktree(analyst_snapshot, repo_root)
                    self._pause_run(
                        cid, state, runs_root, entry_status, str(exc), pause_status
                    )
                    yield _make_orchestrator_event(
                        ctx,
                        self.name,
                        f"{pause_status.value} during Stage 2 (TestAnalyst); "
                        "Coder edits preserved and partial test edits rolled back cleanly.",
                    )
                    return
                raise

            ver_res = run_baseline_verification()
            sec_res = run_security_scan()
            tree_sha = current_git_tree_sha(repo_root)
            ver_txt, ver_json = _format_verification_summary(ver_res, sec_res, tree_sha)

            atomic_write_text(run_dir / ARTIFACT_VERIFICATION_TXT, ver_txt)
            atomic_write_json(run_dir / ARTIFACT_VERIFICATION_JSON, ver_json)
            if is_gate_fix_pass:
                atomic_write_text(run_dir / ARTIFACT_REVERIFICATION_TXT, ver_txt)
                atomic_write_json(run_dir / ARTIFACT_REVERIFICATION_JSON, ver_json)

            if ver_json["ok"]:
                state["verification"] = "PASS"
                state["checkpoint"]["last_completed_step"] = "verify"
                state["checkpoint"]["git_tree_sha"] = tree_sha
                save_state(cid, state, runs_root)
                break

            state["verification"] = "FAIL"
            state["checkpoint"]["last_completed_step"] = "verify_failed"
            state["checkpoint"]["git_tree_sha"] = None
            coder_already_done = False
            if state["iterations"] >= MAX_FIX_ITERATIONS:
                state["status"] = FactoryStatus.HALTED_VERIFICATION_FAILED.value
                state["checkpoint"]["stop_reason"] = (
                    "Deterministic verification failed after MAX_FIX_ITERATIONS."
                )
                save_state(cid, state, runs_root)
                yield _make_orchestrator_event(
                    ctx, self.name, f"Halted {cid}: {state['status']} (Reviewer/Security skipped)."
                )
                return

            state["iterations"] += 1
            last_failure_txt = ver_txt
            save_state(cid, state, runs_root)

        async for ev in self._run_stage4_parallel_reviews(
            ctx, cid, state, runs_root, repo_root, entry_status
        ):
            yield ev

    async def _run_stage4_parallel_reviews(
        self,
        ctx: InvocationContext,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        repo_root: Path,
        entry_status: str,
    ) -> AsyncGenerator[Event, None]:
        run_dir = run_dir_for(cid, runs_root)
        is_gate_fix_pass = entry_status == FactoryStatus.FIX_PENDING.value
        tree_sha = current_git_tree_sha(repo_root)
        substeps: list[str] = list(state["checkpoint"].get("completed_substeps") or [])

        preserve_pass1 = is_gate_fix_pass and (run_dir / ARTIFACT_REVIEW_REPORT).is_file()
        rev_path = (
            run_dir / "13a-rereview-software.md"
            if preserve_pass1
            else run_dir / ARTIFACT_REVIEW_REPORT
        )
        sec_path = (
            run_dir / "13b-rereview-security.md"
            if preserve_pass1
            else run_dir / ARTIFACT_SECURITY_REPORT
        )
        prefix = "rereview" if preserve_pass1 else "review"
        rev_tag = f"{prefix}_sw:{tree_sha}"
        sec_tag = f"{prefix}_sec:{tree_sha}"

        need_rev = rev_tag not in substeps or not rev_path.is_file()
        need_sec = sec_tag not in substeps or not sec_path.is_file()

        review_prompt = (
            "Perform an independent read-only audit using ONLY the untrusted artifacts below.\n\n"
            + "\n\n".join(
                [
                    _build_core_context_block(repo_root),
                    wrap_untrusted_artifact(
                        ARTIFACT_CHANGE_REQUEST, _read_optional(run_dir / ARTIFACT_CHANGE_REQUEST)
                    ),
                    wrap_untrusted_artifact(
                        ARTIFACT_IMPLEMENTATION_PLAN,
                        _read_optional(run_dir / ARTIFACT_IMPLEMENTATION_PLAN),
                    ),
                    wrap_untrusted_artifact("git_diff", get_repo_diff("all").get("diff", "")),
                    wrap_untrusted_artifact(
                        ARTIFACT_VERIFICATION_JSON,
                        _read_optional(run_dir / ARTIFACT_VERIFICATION_JSON),
                    ),
                ]
            )
        )

        stage_agent: BaseAgent | None = None
        if need_rev and need_sec:
            stage_agent = ParallelAgent(
                name="IndependentReviewPipeline",
                description="Concurrent isolated software and security reviews.",
                sub_agents=[
                    build_reviewer_agent(before_model_callback=self._cb_for("ReviewerAgent")),
                    build_security_agent(before_model_callback=self._cb_for("SecurityAgent")),
                ],
            )
        elif need_rev:
            stage_agent = build_reviewer_agent(before_model_callback=self._cb_for("ReviewerAgent"))
        elif need_sec:
            stage_agent = build_security_agent(before_model_callback=self._cb_for("SecurityAgent"))

        outputs: dict[str, str] = {}
        if stage_agent is not None:
            try:
                async for ev in self._run_isolated(ctx, stage_agent, review_prompt, outputs):
                    if outputs.get("ReviewerAgent") and rev_tag not in substeps:
                        atomic_write_text(rev_path, outputs["ReviewerAgent"].strip() + "\n")
                        substeps.append(rev_tag)
                        state["checkpoint"]["completed_substeps"] = substeps
                        save_state(cid, state, runs_root)
                    if outputs.get("SecurityAgent") and sec_tag not in substeps:
                        atomic_write_text(sec_path, outputs["SecurityAgent"].strip() + "\n")
                        substeps.append(sec_tag)
                        state["checkpoint"]["completed_substeps"] = substeps
                        save_state(cid, state, runs_root)
                    yield ev
            except Exception as exc:
                pause_status = _transient_pause_status(exc)
                if pause_status is not None:
                    state["checkpoint"]["completed_substeps"] = substeps
                    self._pause_run(
                        cid, state, runs_root, entry_status, str(exc), pause_status
                    )
                    yield _make_orchestrator_event(
                        ctx, self.name, f"{pause_status.value} during Stage 4 Review."
                    )
                    return
                raise

        rev_text = _read_optional(rev_path).strip()
        sec_text = _read_optional(sec_path).strip()
        if not rev_text or not sec_text:
            raise RuntimeError("Independent review produced empty Reviewer/Security output.")

        if is_gate_fix_pass:
            combined = f"# Re-Review Report\n\n{rev_text}\n\n---\n\n{sec_text}\n"
            atomic_write_text(run_dir / ARTIFACT_REREVIEW_REPORT, combined)

        state["review"] = parse_review_verdict(rev_text).verdict
        state["security"] = parse_review_verdict(sec_text).verdict
        state["checkpoint"]["last_completed_step"] = "review_security"
        state["checkpoint"]["stop_reason"] = None
        state["status"] = FactoryStatus.AWAITING_HUMAN_GATE_2.value
        save_state(cid, state, runs_root)
        yield _make_orchestrator_event(
            ctx,
            self.name,
            f"Stage 4 complete (review={state['review']}, security={state['security']}) "
            f"-> {state['status']}.",
        )

    async def _run_stage5_evidence(
        self,
        ctx: InvocationContext,
        cid: str,
        state: dict[str, Any],
        runs_root: Path,
        repo_root: Path,
    ) -> AsyncGenerator[Event, None]:
        ok_gate, reason = verify_gate_binding(
            cid, "review", runs_root=runs_root, repo_root=repo_root
        )
        if not ok_gate or state["human_gates"].get("review") != "APPROVED":
            state["status"] = FactoryStatus.AWAITING_HUMAN_GATE_2.value
            state["checkpoint"]["stop_reason"] = reason
            save_state(cid, state, runs_root)
            yield _make_orchestrator_event(ctx, self.name, f"Gate 2 verification failed: {reason}")
            return

        run_dir = run_dir_for(cid, runs_root)
        _, deferred = _load_filtered_gate2_fixes(run_dir)
        evid_blocks = [
            wrap_untrusted_artifact(
                ARTIFACT_CHANGE_REQUEST, _read_optional(run_dir / ARTIFACT_CHANGE_REQUEST)
            ),
            wrap_untrusted_artifact(
                ARTIFACT_IMPLEMENTATION_PLAN,
                _read_optional(run_dir / ARTIFACT_IMPLEMENTATION_PLAN),
            ),
            wrap_untrusted_artifact(
                ARTIFACT_TEST_ANALYSIS, _read_optional(run_dir / ARTIFACT_TEST_ANALYSIS)
            ),
            wrap_untrusted_artifact("git_diff", get_repo_diff("all").get("diff", "")),
            wrap_untrusted_artifact(
                ARTIFACT_VERIFICATION_JSON, _read_optional(run_dir / ARTIFACT_VERIFICATION_JSON)
            ),
            wrap_untrusted_artifact(
                ARTIFACT_REVIEW_REPORT, _read_optional(run_dir / ARTIFACT_REVIEW_REPORT)
            ),
            wrap_untrusted_artifact(
                ARTIFACT_SECURITY_REPORT, _read_optional(run_dir / ARTIFACT_SECURITY_REPORT)
            ),
            wrap_untrusted_artifact(
                ARTIFACT_HUMAN_REVIEW_DECISIONS,
                _read_optional(run_dir / ARTIFACT_HUMAN_REVIEW_DECISIONS),
            ),
            wrap_untrusted_artifact("deferred_findings", json.dumps(deferred, indent=2)),
        ]
        rereview_txt = _read_optional(run_dir / ARTIFACT_REREVIEW_REPORT)
        if rereview_txt:
            evid_blocks.append(wrap_untrusted_artifact(ARTIFACT_REREVIEW_REPORT, rereview_txt))

        evid_prompt = (
            f"Consolidate release evidence for {cid}. Do not fabricate un-run checks.\n\n"
            + "\n\n".join(evid_blocks)
        )

        outputs: dict[str, str] = {}
        ev_agent = build_evidence_agent(before_model_callback=self._cb_for("EvidenceAgent"))
        try:
            with authorized_evidence_context(cid, repo_root=repo_root, runs_root=runs_root):
                async for ev in self._run_isolated(ctx, ev_agent, evid_prompt, outputs):
                    yield ev
        except Exception as exc:
            pause_status = _transient_pause_status(exc)
            if pause_status is not None:
                self._pause_run(
                    cid,
                    state,
                    runs_root,
                    FactoryStatus.EVIDENCE_PENDING.value,
                    str(exc),
                    pause_status,
                )
                yield _make_orchestrator_event(
                    ctx, self.name, f"{pause_status.value} at Evidence."
                )
                return
            raise

        summary_md = outputs.get("EvidenceAgent", "").strip() or "# Evidence Summary\n"
        atomic_write_text(run_dir / ARTIFACT_EVIDENCE_SUMMARY, summary_md + "\n")

        tree_sha = current_git_tree_sha(repo_root)
        trace_path = run_dir / ARTIFACT_TRACEABILITY
        existing_trace = _read_optional(trace_path).strip()
        if not existing_trace or tree_sha not in existing_trace:
            trace_md = (
                f"# Traceability Matrix — {cid}\n\n"
                f"- **Verification Status:** `{state['verification']}`\n"
                f"- **Software Review:** `{state['review']}`\n"
                f"- **Security Review:** `{state['security']}`\n"
                f"- **Git Tree SHA:** `{tree_sha}`\n\n"
                f"## Evidence Summary\n\n{existing_trace or summary_md}\n"
            )
            atomic_write_text(trace_path, trace_md)

        factory_run_payload: dict[str, Any] = {
            "change_id": cid,
            "generated_at": utc_now_iso(),
            "recommendation": "READY_FOR_RELEASE_REVIEW"
            if state["verification"] == "PASS"
            else "NOT_READY",
            "git_tree_sha": tree_sha,
            "verification": state["verification"],
            "review": state["review"],
            "security": state["security"],
            "iterations": state["iterations"],
            "human_gates": state["human_gates"],
            "gate_bindings": state.get("gate_bindings", {}),
            "remaining_risks": deferred,
        }
        atomic_write_json(run_dir / ARTIFACT_FACTORY_RUN, factory_run_payload)

        state["checkpoint"]["last_completed_step"] = "evidence"
        state["checkpoint"]["stop_reason"] = None
        state["status"] = FactoryStatus.AWAITING_HUMAN_GATE_3.value
        save_state(cid, state, runs_root)
        yield _make_orchestrator_event(
            ctx, self.name, f"Stage 5 complete -> {state['status']} (awaiting Release Manager)."
        )

    async def _run_async_impl(
        self,
        ctx: InvocationContext,
    ) -> AsyncGenerator[Event, None]:
        cli_cfg = _CLI_CONTEXT.get()
        if cli_cfg is None:
            safe_root = REPO_ROOT.resolve()
            with factory_execution_context(repo_root=safe_root):
                async for ev in self._run_interactive_eval(ctx, safe_root):
                    yield ev
            return

        cid = cli_cfg.change_id
        repo_root = cli_cfg.repo_root
        runs_root = cli_cfg.runs_root
        enforce_branch = cli_cfg.enforce_branch

        with factory_execution_context(cid, repo_root=repo_root, runs_root=runs_root):
            state = load_state(cid, runs_root)
            if state["status"] in {
                FactoryStatus.PAUSED_QUOTA_429.value,
                FactoryStatus.PAUSED_HIGH_DEMAND_503.value,
            }:
                resumed = (
                    state["checkpoint"].get("resume_status")
                    or FactoryStatus.INTAKE_PENDING.value
                )
                state["status"] = resumed
                save_state(cid, state, runs_root)

            current = state["status"]
            if current == FactoryStatus.INTAKE_PENDING.value:
                async for ev in self._run_stage1_intake_and_plan(
                    ctx, cid, state, runs_root, repo_root
                ):
                    yield ev
                return

            if current in {
                FactoryStatus.IMPLEMENTATION_PENDING.value,
                FactoryStatus.FIX_PENDING.value,
            }:
                async for ev in self._run_stage2_to_4_impl_verify_review(
                    ctx,
                    cid,
                    state,
                    runs_root,
                    repo_root,
                    enforce_branch=enforce_branch,
                ):
                    yield ev
                return

            if current == FactoryStatus.EVIDENCE_PENDING.value:
                async for ev in self._run_stage5_evidence(ctx, cid, state, runs_root, repo_root):
                    yield ev
                return

            yield _make_orchestrator_event(
                ctx,
                self.name,
                f"Run {cid} is parked at deterministic gate/terminal state '{current}'. "
                "Use scripts/approve_gate.py to record a human decision before advancing.",
            )


independent_review_pipeline = ParallelAgent(
    name="IndependentReviewPipeline",
    description="Runs software review and security review independently.",
    sub_agents=[reviewer_agent, security_agent],
)

factory_orchestrator = FactoryOrchestratorAgent(
    name="FactoryOrchestratorAgent",
    description="Deterministic UADY CampusFlow Software Factory Orchestrator.",
    sub_agents=[
        build_intake_agent(),
        build_planner_agent(),
        build_coder_agent(),
        build_test_analyst_agent(),
        ParallelAgent(
            name="IndependentReviewPipeline",
            description="Runs software review and security review independently.",
            sub_agents=[build_reviewer_agent(), build_security_agent()],
        ),
        build_evidence_agent(),
    ],
)
