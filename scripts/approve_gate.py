from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.contracts import FindingDispositionRecord, extract_must_fix_ids  # noqa: E402
from factory_app.secret_scanner import redact_secrets  # noqa: E402
from factory_app.state import (  # noqa: E402
    ARTIFACT_CHANGE_REQUEST,
    ARTIFACT_EVIDENCE_SUMMARY,
    ARTIFACT_FACTORY_RUN,
    ARTIFACT_HUMAN_PLAN_APPROVAL,
    ARTIFACT_HUMAN_REQUIREMENT_DECISION,
    ARTIFACT_HUMAN_REVIEW_DECISIONS,
    ARTIFACT_IMPLEMENTATION_PLAN,
    ARTIFACT_INTAKE_REPORT,
    ARTIFACT_PO_CLARIFICATION,
    ARTIFACT_RELEASE_DECISION,
    ARTIFACT_REREVIEW_REPORT,
    ARTIFACT_REVIEW_REPORT,
    ARTIFACT_SECURITY_REPORT,
    ARTIFACT_TRACEABILITY,
    ARTIFACT_VERIFICATION_JSON,
    MAX_FIX_ITERATIONS,
    RUNS_DIR,
    VALID_GATE_DECISIONS,
    VALID_GATES,
    FactoryStatus,
    atomic_write_json,
    atomic_write_text,
    compute_gate_artifact_sha,
    current_git_tree_sha,
    human_decision_filename,
    load_state,
    run_dir_for,
    save_state,
    sha256_text,
    utc_now_iso,
    validate_change_id,
    verify_gate_binding,
)

_FINDING_SPLIT_RE = re.compile(
    r",(?=\s*[A-Za-z0-9_-]+\s*:\s*(?:ACCEPTED|MODIFIED|REJECTED|DEFERRED)\b)",
    re.IGNORECASE,
)


def parse_findings_arg(raw: str) -> list[dict[str, str]]:
    """Parse '--findings' JSON file/string or comma-safe 'ID:DISPOSITION[:NOTE]' entries."""
    cleaned = raw.strip()
    if not cleaned:
        return []

    if cleaned.startswith("["):
        loaded = json.loads(cleaned)
        return [
            FindingDispositionRecord.model_validate(item).model_dump() for item in loaded
        ]

    is_existing_file = False
    if "\n" not in cleaned and "\r" not in cleaned:
        try:
            candidate_file = Path(cleaned)
            is_existing_file = candidate_file.is_file()
        except OSError:
            is_existing_file = False
    if is_existing_file:
        loaded = json.loads(Path(cleaned).read_text(encoding="utf-8"))
        return [
            FindingDispositionRecord.model_validate(item).model_dump() for item in loaded
        ]

    records: list[dict[str, str]] = []
    for entry in _FINDING_SPLIT_RE.split(cleaned):
        item_text = entry.strip()
        if not item_text:
            continue
        parts = item_text.split(":", 2)
        if len(parts) < 2:
            raise ValueError(
                f"Invalid finding entry {item_text!r}; expected ID:DISPOSITION[:NOTE]"
            )
        rec = FindingDispositionRecord.model_validate(
            {
                "finding_id": parts[0].strip().upper(),
                "disposition": parts[1].strip().upper(),
                "note": parts[2].strip() if len(parts) == 3 else "",
            }
        )
        records.append(rec.model_dump())
    return records


def _validate_actor(actor: str) -> str:
    cleaned = actor.strip()
    if not cleaned or "TODO" in cleaned.upper():
        raise ValueError(
            'Human gate decision requires an explicit \'--actor "<Name> (<Role>)"\' '
            "(never placeholder TODO)."
        )
    return cleaned


def _carry_forward_prior_deferred(
    decision_path: Path,
    current_findings: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Preserve prior-iteration DEFERRED items unless superseded by a newer disposition."""
    if not decision_path.is_file():
        return current_findings
    try:
        existing = json.loads(decision_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return current_findings
    if not isinstance(existing, dict):
        return current_findings

    prior_deferred: dict[str, dict[str, str]] = {}
    history = existing.get("decision_history")
    entries = history if isinstance(history, list) and history else [existing]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for item in entry.get("findings") or []:
            fid = str(item.get("finding_id", "")).upper()
            if not fid:
                continue
            if item.get("disposition") == "DEFERRED":
                prior_deferred[fid] = dict(item)
            else:
                prior_deferred.pop(fid, None)

    current_ids = {item["finding_id"].upper() for item in current_findings}
    carried = [item for fid, item in prior_deferred.items() if fid not in current_ids]
    return [*current_findings, *carried]


def _append_decision_json(path: Path, entry: dict[str, Any]) -> dict[str, Any]:
    history: list[dict[str, Any]] = []
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                prev_hist = existing.get("decision_history")
                if isinstance(prev_hist, list):
                    history.extend(prev_hist)
                elif "decision" in existing:
                    history.append(existing)
        except json.JSONDecodeError:
            pass
    history.append(dict(entry))
    merged = dict(entry)
    merged["decision_history"] = history
    atomic_write_json(path, merged)
    return merged


def _assert_nonempty_file(path: Path, label: str) -> None:
    if not path.is_file() or not path.read_text(encoding="utf-8").strip():
        raise ValueError(f"Missing or empty required artifact for gate: {label} ({path.name})")


def _validate_verification_json(run_dir: Path, repo_root: Path) -> None:
    ver_path = run_dir / ARTIFACT_VERIFICATION_JSON
    _assert_nonempty_file(ver_path, "Deterministic Verification JSON")
    try:
        ver_data = json.loads(ver_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Corrupt {ARTIFACT_VERIFICATION_JSON}: {exc}") from exc
    if not isinstance(ver_data, dict) or ver_data.get("ok") is not True:
        raise ValueError(f"{ARTIFACT_VERIFICATION_JSON} does not confirm ok=true")
    if ver_data.get("git_tree_sha") != current_git_tree_sha(repo_root):
        raise ValueError("Working tree modified after 07-verification.json; re-verify first")


def _active_must_fix_ids(run_dir: Path, iterations: int) -> set[str]:
    rereview_path = run_dir / ARTIFACT_REREVIEW_REPORT
    if iterations > 0 and rereview_path.is_file():
        return extract_must_fix_ids(rereview_path.read_text(encoding="utf-8"))
    combined = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (run_dir / ARTIFACT_REVIEW_REPORT, run_dir / ARTIFACT_SECURITY_REPORT)
        if path.is_file()
    )
    return extract_must_fix_ids(combined)


def _apply_requirements_gate(
    cid: str,
    decision: str,
    reason: str,
    actor: str,
    state: dict[str, Any],
    run_dir: Path,
    repo_root: Path,
) -> None:
    allowed = {
        FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value,
        FactoryStatus.INTAKE_PENDING.value,
    }
    if state["status"] not in allowed:
        raise ValueError(
            f"Gate 'requirements' invalid in status {state['status']!r}; expected {sorted(allowed)}"
        )
    md = (
        f"# Human Gate 0 (Requirements) Decision — {cid}\n\n"
        f"- **Decision:** `{decision}`\n"
        f"- **Recorded By:** {actor}\n"
        f"- **Reason / Policy Clarification:** {reason}\n"
    )
    atomic_write_text(run_dir / ARTIFACT_HUMAN_REQUIREMENT_DECISION, redact_secrets(md))

    if decision == "APPROVED":
        cr_matches = sorted((repo_root / "change_requests").glob(f"{cid}-*.md"))
        if cr_matches:
            refreshed = redact_secrets(cr_matches[0].read_text(encoding="utf-8"))
            atomic_write_text(run_dir / ARTIFACT_CHANGE_REQUEST, refreshed)
        clar_md = (
            f"# Product Owner Clarification — {cid}\n\n"
            f"- **Approved By:** {actor}\n"
            f"- **Binding Policy Clarification:**\n\n{reason}\n"
        )
        atomic_write_text(run_dir / ARTIFACT_PO_CLARIFICATION, redact_secrets(clar_md))
        state["clarification_ref"] = ARTIFACT_PO_CLARIFICATION
        state["checkpoint"]["last_completed_step"] = None
        state["checkpoint"]["completed_substeps"] = []
        state["checkpoint"]["stop_reason"] = None
        state["status"] = FactoryStatus.INTAKE_PENDING.value
    elif decision == "REJECTED":
        state["status"] = FactoryStatus.PLAN_REJECTED.value
    elif decision == "DEFERRED":
        state["status"] = FactoryStatus.PLAN_DEFERRED.value
    else:
        state["status"] = FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value


def _apply_plan_gate(
    cid: str,
    decision: str,
    reason: str,
    actor: str,
    state: dict[str, Any],
    run_dir: Path,
) -> None:
    if state["status"] != FactoryStatus.AWAITING_HUMAN_GATE_1.value:
        raise ValueError(
            f"Gate 'plan' requires status 'AWAITING_HUMAN_GATE_1'; found {state['status']!r}"
        )
    if decision == "APPROVED":
        _assert_nonempty_file(run_dir / ARTIFACT_IMPLEMENTATION_PLAN, "Implementation Plan")

    md = (
        f"# Human Gate 1 (Plan) Decision — {cid}\n\n"
        f"- **Decision:** `{decision}`\n"
        f"- **Recorded By:** {actor}\n"
        f"- **Reason / Guidance:** {reason}\n"
    )
    atomic_write_text(run_dir / ARTIFACT_HUMAN_PLAN_APPROVAL, redact_secrets(md))

    if decision == "APPROVED":
        state["status"] = FactoryStatus.IMPLEMENTATION_PENDING.value
        state["checkpoint"]["stop_reason"] = None
    elif decision == "MODIFIED":
        state["human_gates"]["plan"] = "PENDING"
        state["checkpoint"]["last_completed_step"] = "intake"
        state["checkpoint"]["stop_reason"] = reason
        state["status"] = FactoryStatus.INTAKE_PENDING.value
    elif decision == "REJECTED":
        state["status"] = FactoryStatus.PLAN_REJECTED.value
    else:
        state["status"] = FactoryStatus.PLAN_DEFERRED.value


def _apply_review_gate(
    cid: str,
    decision: str,
    reason: str,
    actor: str,
    findings: list[dict[str, str]],
    override_must_fix: bool,
    state: dict[str, Any],
    run_dir: Path,
    repo_root: Path,
) -> None:
    if state["status"] != FactoryStatus.AWAITING_HUMAN_GATE_2.value:
        raise ValueError(
            f"Gate 'review' requires status 'AWAITING_HUMAN_GATE_2'; found {state['status']!r}"
        )
    if state.get("verification") != "PASS":
        raise ValueError("Cannot record Gate 2 review decision unless verification == 'PASS'")

    _validate_verification_json(run_dir, repo_root)
    _assert_nonempty_file(run_dir / ARTIFACT_REVIEW_REPORT, "Software Review Report")
    _assert_nonempty_file(run_dir / ARTIFACT_SECURITY_REPORT, "Security Review Report")

    lines = [
        f"# Human Gate 2 (Review & Security) Decisions — {cid}",
        "",
        f"- **Run Decision:** `{decision}`",
        f"- **Recorded By:** {actor}",
        f"- **Rationale:** {reason}",
    ]
    if findings:
        lines.append("\n## Per-Finding Dispositions")
        for item in findings:
            lines.append(
                f"- `{item['finding_id']}` -> **{item['disposition']}**"
                + (f": {item['note']}" if item.get("note") else "")
            )
    atomic_write_text(
        run_dir / ARTIFACT_HUMAN_REVIEW_DECISIONS, redact_secrets("\n".join(lines) + "\n")
    )

    if decision == "REJECTED":
        state["status"] = FactoryStatus.RELEASE_REJECTED.value
        return
    if decision == "DEFERRED":
        state["status"] = FactoryStatus.PLAN_DEFERRED.value
        return

    fix_items = [f for f in findings if f["disposition"] in {"ACCEPTED", "MODIFIED"}]
    if decision == "MODIFIED" or fix_items:
        if state["iterations"] >= MAX_FIX_ITERATIONS:
            state["status"] = FactoryStatus.HALTED_MAX_ITERATIONS.value
            state["checkpoint"]["stop_reason"] = "MAX_FIX_ITERATIONS reached at Human Gate 2."
            return
        state["iterations"] += 1
        state["human_gates"]["review"] = "MODIFIED"
        state["verification"] = "NOT_RUN"
        state["checkpoint"]["last_completed_step"] = None
        state["checkpoint"]["completed_substeps"] = []
        state["checkpoint"]["stop_reason"] = None
        state["status"] = FactoryStatus.FIX_PENDING.value
        return

    has_must_fix = state.get("review") == "MUST_FIX" or state.get("security") == "MUST_FIX"
    if has_must_fix and not override_must_fix:
        must_fix_ids = _active_must_fix_ids(run_dir, int(state.get("iterations", 0)))
        if not must_fix_ids:
            raise ValueError(
                "Unstructured MUST_FIX verdict present: pass '--override-must-fix' with "
                "explicit false-positive rationale or send back via MODIFIED."
            )
        documented_rejected = {
            f["finding_id"].upper()
            for f in findings
            if f["disposition"] == "REJECTED" and f.get("note", "").strip()
        }
        uncovered = sorted(must_fix_ids - documented_rejected)
        if uncovered:
            raise ValueError(
                f"Unresolved MUST_FIX finding(s) {uncovered} cannot be bypassed; specify "
                "'ID:ACCEPTED/MODIFIED' for Fix, 'ID:REJECTED:<reason>' for each false positive, "
                "or '--override-must-fix'."
            )
    state["status"] = FactoryStatus.EVIDENCE_PENDING.value
    state["checkpoint"]["stop_reason"] = None


def _apply_release_gate(
    decision: str,
    state: dict[str, Any],
    run_dir: Path,
    repo_root: Path,
) -> None:
    if state["status"] != FactoryStatus.AWAITING_HUMAN_GATE_3.value:
        raise ValueError(
            f"Gate 'release' requires status 'AWAITING_HUMAN_GATE_3'; found {state['status']!r}"
        )
    if state.get("verification") != "PASS":
        raise ValueError("Cannot approve release unless verification == 'PASS'")

    for req in (
        ARTIFACT_INTAKE_REPORT,
        ARTIFACT_IMPLEMENTATION_PLAN,
        ARTIFACT_VERIFICATION_JSON,
        ARTIFACT_REVIEW_REPORT,
        ARTIFACT_SECURITY_REPORT,
        ARTIFACT_EVIDENCE_SUMMARY,
        ARTIFACT_TRACEABILITY,
        ARTIFACT_FACTORY_RUN,
    ):
        _assert_nonempty_file(run_dir / req, req)
    _validate_verification_json(run_dir, repo_root)

    if decision == "APPROVED":
        state["status"] = FactoryStatus.READY_FOR_HUMAN_MERGE.value
        state["checkpoint"]["stop_reason"] = None
    elif decision == "REJECTED":
        state["status"] = FactoryStatus.RELEASE_REJECTED.value
    elif decision == "DEFERRED":
        state["status"] = FactoryStatus.PLAN_DEFERRED.value
    else:
        if state["iterations"] >= MAX_FIX_ITERATIONS:
            state["status"] = FactoryStatus.HALTED_MAX_ITERATIONS.value
            state["checkpoint"]["stop_reason"] = "MAX_FIX_ITERATIONS reached at Human Gate 3."
        else:
            state["iterations"] += 1
            state["human_gates"]["release"] = "PENDING"
            state["human_gates"]["review"] = "PENDING"
            state["verification"] = "NOT_RUN"
            state["checkpoint"]["last_completed_step"] = None
            state["checkpoint"]["completed_substeps"] = []
            state["status"] = FactoryStatus.FIX_PENDING.value


def _safe_gate_sha(
    cid: str,
    norm_gate: str,
    effective_runs: Path,
    repo_root: Path,
) -> str:
    try:
        return compute_gate_artifact_sha(
            cid, norm_gate, runs_root=effective_runs, repo_root=repo_root
        )
    except FileNotFoundError:
        return sha256_text("")


def record_gate_decision(
    change_id: str,
    gate: str,
    decision: str,
    reason: str,
    *,
    actor: str,
    findings: list[dict[str, str]] | None = None,
    override_must_fix: bool = False,
    repo_root: Path = ROOT,
    runs_root: Path | None = None,
) -> dict[str, Any]:
    """Validate preconditions, record SHA-256 gate binding, and atomically advance state."""
    cid = validate_change_id(change_id)
    norm_gate = gate.strip().lower()
    norm_decision = decision.strip().upper()
    clean_reason = redact_secrets(reason.strip())
    clean_actor = redact_secrets(_validate_actor(actor))

    if norm_gate not in VALID_GATES:
        raise ValueError(f"Invalid gate {gate!r}; expected one of {VALID_GATES}")
    if norm_decision not in VALID_GATE_DECISIONS:
        raise ValueError(
            f"Invalid decision {decision!r}; expected one of {VALID_GATE_DECISIONS}"
        )
    if not clean_reason:
        raise ValueError("Human gate decision requires a non-empty reason")

    default_runs = repo_root / "runs" if repo_root != ROOT else RUNS_DIR
    effective_runs = (runs_root or default_runs).resolve()
    run_dir = run_dir_for(cid, effective_runs)
    prior_state = load_state(cid, effective_runs)
    state = copy.deepcopy(prior_state)

    decision_path = run_dir / human_decision_filename(norm_gate)
    parsed_findings = list(findings or [])
    if norm_gate == "review":
        parsed_findings = _carry_forward_prior_deferred(decision_path, parsed_findings)

    state["human_gates"][norm_gate] = norm_decision

    if norm_gate == "requirements":
        _apply_requirements_gate(
            cid, norm_decision, clean_reason, clean_actor, state, run_dir, repo_root
        )
    elif norm_gate == "plan":
        _apply_plan_gate(cid, norm_decision, clean_reason, clean_actor, state, run_dir)
    elif norm_gate == "review":
        _apply_review_gate(
            cid,
            norm_decision,
            clean_reason,
            clean_actor,
            parsed_findings,
            override_must_fix,
            state,
            run_dir,
            repo_root,
        )
    else:
        _apply_release_gate(norm_decision, state, run_dir, repo_root)

    artifact_sha = (
        compute_gate_artifact_sha(cid, norm_gate, runs_root=effective_runs, repo_root=repo_root)
        if norm_decision == "APPROVED"
        else _safe_gate_sha(cid, norm_gate, effective_runs, repo_root)
    )
    now = utc_now_iso()
    recorded_decision = (
        state["human_gates"][norm_gate]
        if state["human_gates"][norm_gate] != "PENDING"
        else norm_decision
    )
    state.setdefault("gate_bindings", {})[norm_gate] = {
        "decision": recorded_decision,
        "approved_sha256": artifact_sha,
        "recorded_at": now,
        "recorded_by": clean_actor,
    }

    evidence_entry: dict[str, Any] = {
        "change_id": cid,
        "gate": norm_gate,
        "decision": recorded_decision,
        "reason": clean_reason,
        "approved_sha256": artifact_sha,
        "recorded_at": now,
        "recorded_by": clean_actor,
        "resulting_status": state["status"],
    }
    if parsed_findings:
        evidence_entry["findings"] = parsed_findings

    saved_record = _append_decision_json(decision_path, evidence_entry)
    if norm_gate == "release":
        atomic_write_json(run_dir / ARTIFACT_RELEASE_DECISION, saved_record)
    save_state(cid, state, effective_runs)

    if state["human_gates"][norm_gate] == "APPROVED":
        ok, msg = verify_gate_binding(
            cid, norm_gate, runs_root=effective_runs, repo_root=repo_root
        )
        if not ok:
            save_state(cid, prior_state, effective_runs)
            raise ValueError(f"Gate '{norm_gate}' binding verification failed: {msg}")

    return saved_record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Record a SHA-256-bound Human Gate decision for a factory run."
    )
    parser.add_argument("change_id", help="Change Request ID (e.g. CR-001)")
    parser.add_argument("gate", help=f"Gate name: {', '.join(VALID_GATES)}")
    parser.add_argument("decision", help=f"Decision: {', '.join(VALID_GATE_DECISIONS)}")
    parser.add_argument("reason", nargs="+", help="Human justification / policy clarification")
    parser.add_argument(
        "--actor",
        "--by",
        dest="actor",
        default=os.environ.get("FACTORY_ACTOR", ""),
        help="Accountable human name and role, e.g. 'Ana Lopez (Tech Lead)'",
    )
    parser.add_argument(
        "--findings",
        default="",
        help="Gate 2 per-finding triage: 'RF-01:ACCEPTED,SEC-01:MODIFIED:note,RF-02:REJECTED:why'",
    )
    parser.add_argument(
        "--override-must-fix",
        action="store_true",
        help="Explicitly override a false-positive MUST_FIX at Gate 2 when documented in reason",
    )
    args = parser.parse_args(argv)
    try:
        parsed_findings = parse_findings_arg(args.findings) if args.findings else []
        record = record_gate_decision(
            args.change_id,
            args.gate,
            args.decision,
            " ".join(args.reason),
            actor=args.actor,
            findings=parsed_findings,
            override_must_fix=args.override_must_fix,
        )
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc

    print(
        f"Recorded {record['gate']}: {record['decision']} "
        f"(status -> {record['resulting_status']}, sha256={record['approved_sha256'][:12]}...)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
