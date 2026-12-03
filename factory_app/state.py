from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any

from .secret_scanner import is_symlink_or_junction

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = REPO_ROOT / "runs"

MAX_FIX_ITERATIONS = 2
CHANGE_ID_RE = re.compile(r"^CR-\d{3}$")

VALID_GATES = ("requirements", "plan", "review", "release")
VALID_GATE_DECISIONS = ("APPROVED", "MODIFIED", "REJECTED", "DEFERRED")
VALID_FINDING_DISPOSITIONS = ("ACCEPTED", "MODIFIED", "REJECTED", "DEFERRED")

# Course Spec Section 17 canonical artifact filenames under runs/<CR-ID>/
ARTIFACT_CHANGE_REQUEST = "00-change-request.md"
ARTIFACT_PO_CLARIFICATION = "00b-po-clarification.md"
ARTIFACT_INTAKE_REPORT = "01-intake-report.md"
ARTIFACT_HUMAN_REQUIREMENT_DECISION = "02-human-requirement-decision.md"
ARTIFACT_IMPLEMENTATION_PLAN = "03-implementation-plan.md"
ARTIFACT_HUMAN_PLAN_APPROVAL = "04-human-plan-approval.md"
ARTIFACT_CODER_REPORT = "05-coder-report.md"
ARTIFACT_TEST_ANALYSIS = "06-test-analysis.md"
ARTIFACT_VERIFICATION_TXT = "07-verification.txt"
ARTIFACT_VERIFICATION_JSON = "07-verification.json"
ARTIFACT_REVIEW_REPORT = "08-review-report.md"
ARTIFACT_SECURITY_REPORT = "09-security-report.md"
ARTIFACT_HUMAN_REVIEW_DECISIONS = "10-human-review-decisions.md"
ARTIFACT_FIX_REPORT = "11-fix-report.md"
ARTIFACT_REVERIFICATION_TXT = "12-re-verification.txt"
ARTIFACT_REVERIFICATION_JSON = "12-re-verification.json"
ARTIFACT_REREVIEW_REPORT = "13-re-review.md"
ARTIFACT_EVIDENCE_SUMMARY = "14-evidence-summary.md"
ARTIFACT_TRACEABILITY = "traceability.md"
ARTIFACT_FACTORY_RUN = "factory-run.json"
ARTIFACT_RELEASE_DECISION = "15-release-decision.json"
ARTIFACT_FACTORY_STATE = "factory-state.json"

ARTIFACTS: dict[str, str] = {
    "change_request": ARTIFACT_CHANGE_REQUEST,
    "po_clarification": ARTIFACT_PO_CLARIFICATION,
    "intake_report": ARTIFACT_INTAKE_REPORT,
    "human_requirement_decision": ARTIFACT_HUMAN_REQUIREMENT_DECISION,
    "implementation_plan": ARTIFACT_IMPLEMENTATION_PLAN,
    "human_plan_approval": ARTIFACT_HUMAN_PLAN_APPROVAL,
    "coder_report": ARTIFACT_CODER_REPORT,
    "test_analysis": ARTIFACT_TEST_ANALYSIS,
    "verification_txt": ARTIFACT_VERIFICATION_TXT,
    "verification_json": ARTIFACT_VERIFICATION_JSON,
    "review_report": ARTIFACT_REVIEW_REPORT,
    "security_report": ARTIFACT_SECURITY_REPORT,
    "human_review_decisions": ARTIFACT_HUMAN_REVIEW_DECISIONS,
    "fix_report": ARTIFACT_FIX_REPORT,
    "reverification_txt": ARTIFACT_REVERIFICATION_TXT,
    "reverification_json": ARTIFACT_REVERIFICATION_JSON,
    "rereview_report": ARTIFACT_REREVIEW_REPORT,
    "evidence_summary": ARTIFACT_EVIDENCE_SUMMARY,
    "traceability": ARTIFACT_TRACEABILITY,
    "factory_run": ARTIFACT_FACTORY_RUN,
    "release_decision": ARTIFACT_RELEASE_DECISION,
    "factory_state": ARTIFACT_FACTORY_STATE,
}

_PRODUCT_SNAPSHOT_ROOTS = ("campusflow", "tests/product")
_IMMUTABLE_CONTRACT_FILES = ("docs/REQUIREMENTS.md", "docs/SPEC.md", "pyproject.toml")
_SKIP_DIR_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache"}


class FactoryStatus(StrEnum):
    """Deterministic finite-state-machine states for an orchestrated CR run."""

    INTAKE_PENDING = "INTAKE_PENDING"
    HUMAN_CLARIFICATION_REQUIRED = "HUMAN_CLARIFICATION_REQUIRED"
    AWAITING_HUMAN_GATE_1 = "AWAITING_HUMAN_GATE_1"
    PLAN_REJECTED = "PLAN_REJECTED"
    PLAN_DEFERRED = "PLAN_DEFERRED"
    IMPLEMENTATION_PENDING = "IMPLEMENTATION_PENDING"
    FIX_PENDING = "FIX_PENDING"
    AWAITING_HUMAN_GATE_2 = "AWAITING_HUMAN_GATE_2"
    HALTED_VERIFICATION_FAILED = "HALTED_VERIFICATION_FAILED"
    HALTED_MAX_ITERATIONS = "HALTED_MAX_ITERATIONS"
    EVIDENCE_PENDING = "EVIDENCE_PENDING"
    AWAITING_HUMAN_GATE_3 = "AWAITING_HUMAN_GATE_3"
    RELEASE_REJECTED = "RELEASE_REJECTED"
    READY_FOR_HUMAN_MERGE = "READY_FOR_HUMAN_MERGE"
    PAUSED_QUOTA_429 = "PAUSED_QUOTA_429"
    PAUSED_HIGH_DEMAND_503 = "PAUSED_HIGH_DEMAND_503"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def validate_change_id(change_id: str) -> str:
    """Normalize and validate Change Request ID strictly against CR-NNN."""
    normalized = change_id.strip().upper()
    if not CHANGE_ID_RE.fullmatch(normalized):
        raise ValueError(f"Invalid change_id {change_id!r}; expected format CR-NNN")
    return normalized


def human_decision_filename(gate: str) -> str:
    """Return canonical per-gate JSON decision filename."""
    normalized = gate.strip().lower()
    if normalized not in VALID_GATES:
        raise ValueError(f"Invalid gate {gate!r}; expected one of {VALID_GATES}")
    return f"human-{normalized}-decision.json"


def run_dir_for(change_id: str, runs_root: Path | None = None) -> Path:
    """Return validated run directory path under runs/<CR-ID>/."""
    cid = validate_change_id(change_id)
    base = (runs_root or RUNS_DIR).resolve()
    target = (base / cid).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"Run path escapes runs directory: {target}")
    return target


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via same-directory temp file, fsync, and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically serialize JSON payload with deterministic formatting."""
    atomic_write_text(path, json.dumps(payload, indent=2) + "\n")


def sha256_text(text: str) -> str:
    """Return SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    """Return SHA-256 hex digest of a file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_initial_state(change_id: str) -> dict[str, Any]:
    """Build initial factory-state.json schema compatible with starter and ADR-001."""
    cid = validate_change_id(change_id)
    now = utc_now_iso()
    return {
        "change_id": cid,
        "created_at": now,
        "updated_at": now,
        "status": FactoryStatus.INTAKE_PENDING.value,
        "human_gates": {
            "requirements": "PENDING",
            "plan": "PENDING",
            "review": "PENDING",
            "release": "PENDING",
        },
        "gate_bindings": {},
        "clarification_ref": None,
        "checkpoint": {
            "last_completed_step": None,
            "completed_substeps": [],
            "stop_reason": None,
            "git_tree_sha": None,
        },
        "verification": "NOT_RUN",
        "review": "NOT_RUN",
        "security": "NOT_RUN",
        "iterations": 0,
    }


def _normalize_state(state: dict[str, Any], change_id: str) -> dict[str, Any]:
    """Backfill ADR-001 fields gracefully when loading starter v1 state files."""
    normalized = dict(state)
    normalized.setdefault("change_id", change_id)
    normalized.setdefault("created_at", utc_now_iso())
    normalized.setdefault("updated_at", normalized["created_at"])
    normalized.setdefault("status", FactoryStatus.INTAKE_PENDING.value)
    gates = dict(normalized.get("human_gates") or {})
    for gate in VALID_GATES:
        gates.setdefault(gate, "PENDING")
    normalized["human_gates"] = gates
    normalized.setdefault("gate_bindings", {})
    normalized.setdefault("clarification_ref", None)
    checkpoint = dict(normalized.get("checkpoint") or {})
    checkpoint.setdefault("last_completed_step", None)
    checkpoint.setdefault("completed_substeps", [])
    checkpoint.setdefault("stop_reason", None)
    checkpoint.setdefault("git_tree_sha", None)
    normalized["checkpoint"] = checkpoint
    normalized.setdefault("verification", "NOT_RUN")
    normalized.setdefault("review", "NOT_RUN")
    normalized.setdefault("security", "NOT_RUN")
    normalized.setdefault("iterations", 0)
    return normalized


def load_state(change_id: str, runs_root: Path | None = None) -> dict[str, Any]:
    """Load and normalize runs/<CR-ID>/factory-state.json."""
    cid = validate_change_id(change_id)
    state_path = run_dir_for(cid, runs_root) / ARTIFACT_FACTORY_STATE
    if not state_path.is_file():
        raise FileNotFoundError(f"Run state not found for {cid}: {state_path}")
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Corrupt state file (expected JSON object): {state_path}")
    return _normalize_state(raw, cid)


def save_state(
    change_id: str,
    state: dict[str, Any],
    runs_root: Path | None = None,
) -> Path:
    """Persist factory-state.json atomically with refreshed updated_at timestamp."""
    cid = validate_change_id(change_id)
    normalized = _normalize_state(state, cid)
    normalized["updated_at"] = utc_now_iso()
    state_path = run_dir_for(cid, runs_root) / ARTIFACT_FACTORY_STATE
    atomic_write_json(state_path, normalized)
    return state_path


def run_git_command(
    repo_root: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 15,
) -> subprocess.CompletedProcess[str] | None:
    """Execute a bounded git command using the resolved git executable."""
    git_bin = shutil.which("git")
    if git_bin is None:
        return None
    try:
        return subprocess.run(  # noqa: S603 - resolved git binary and bounded static argv
            [git_bin, "-C", str(repo_root), *args],
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except OSError:
        return None


def _is_git_repo_root(repo_root: Path) -> bool:
    completed = run_git_command(repo_root, ["rev-parse", "--show-toplevel"])
    if completed is None or completed.returncode != 0:
        return False
    return Path(completed.stdout.strip()).resolve() == repo_root.resolve()


def has_git_head(repo_root: Path | None = None) -> bool:
    """Return True if repo_root is a git repo root with an existing HEAD commit."""
    root = (repo_root or REPO_ROOT).resolve()
    if not _is_git_repo_root(root):
        return False
    completed = run_git_command(root, ["rev-parse", "--verify", "HEAD"])
    return completed is not None and completed.returncode == 0


def current_git_branch(repo_root: Path | None = None) -> str:
    """Return active git branch if repo_root is a git repository root, else empty string."""
    root = (repo_root or REPO_ROOT).resolve()
    if not _is_git_repo_root(root):
        return ""
    completed = run_git_command(root, ["branch", "--show-current"])
    if completed is not None and completed.returncode == 0 and completed.stdout.strip():
        return completed.stdout.strip()
    symbolic = run_git_command(root, ["symbolic-ref", "--short", "HEAD"])
    if symbolic is not None and symbolic.returncode == 0:
        return symbolic.stdout.strip()
    return ""


def current_git_tree_sha(repo_root: Path | None = None) -> str:
    """Compute a deterministic digest of HEAD^{tree}, product/test files, and core contracts.

    Scoped to campusflow/, tests/product/, and immutable contract files so unrelated edits
    in tests/factory/ or tests/eval/ never invalidate active CR verification hashes.
    """
    root = (repo_root or REPO_ROOT).resolve()
    digest = hashlib.sha256()

    if has_git_head(root):
        head_tree = run_git_command(root, ["rev-parse", "HEAD^{tree}"])
        tree_id = head_tree.stdout.strip() if head_tree and head_tree.returncode == 0 else "NO_TREE"
        digest.update(f"HEAD_TREE:{tree_id}\n".encode("utf-8"))
    else:
        digest.update(b"HEAD_TREE:UNBORN\n")

    for area in _PRODUCT_SNAPSHOT_ROOTS:
        base = root / area
        if not base.is_dir() or is_symlink_or_junction(base):
            continue
        for file_path in sorted(base.rglob("*")):
            if not file_path.is_file() or is_symlink_or_junction(file_path):
                continue
            rel = file_path.relative_to(root)
            if any(part in _SKIP_DIR_PARTS for part in rel.parts) or file_path.suffix == ".pyc":
                continue
            digest.update(f"{rel.as_posix()}:{sha256_file(file_path)}\n".encode("utf-8"))

    for rel_contract in _IMMUTABLE_CONTRACT_FILES:
        contract_path = root / rel_contract
        if contract_path.is_file() and not is_symlink_or_junction(contract_path):
            digest.update(f"{rel_contract}:{sha256_file(contract_path)}\n".encode("utf-8"))
        else:
            digest.update(f"{rel_contract}:MISSING\n".encode("utf-8"))

    return digest.hexdigest()


def is_clean_product_worktree(repo_root: Path | None = None) -> bool:
    """Return True if campusflow/ and tests/product/ have no uncommitted git diffs."""
    root = (repo_root or REPO_ROOT).resolve()
    if not has_git_head(root):
        return True
    completed = run_git_command(
        root,
        ["status", "--porcelain", "--", "campusflow", "tests/product"],
    )
    if completed is None or completed.returncode != 0:
        return False
    return completed.stdout.strip() == ""


def snapshot_product_worktree(repo_root: Path | None = None) -> dict[str, str]:
    """Capture current .py contents under campusflow/ and tests/product/ for safe 429 rollback."""
    root = (repo_root or REPO_ROOT).resolve()
    snapshot: dict[str, str] = {}
    for rel_root in _PRODUCT_SNAPSHOT_ROOTS:
        folder = root / rel_root
        if not folder.is_dir():
            continue
        for file_path in sorted(folder.rglob("*.py")):
            if file_path.is_symlink():
                continue
            rel = file_path.relative_to(root)
            if any(part in _SKIP_DIR_PARTS for part in rel.parts):
                continue
            snapshot[rel.as_posix()] = file_path.read_text(encoding="utf-8")
    return snapshot


def rollback_product_worktree(
    snapshot: dict[str, str] | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Restore campusflow/ and tests/product/ to a stage snapshot or git HEAD."""
    root = (repo_root or REPO_ROOT).resolve()
    if snapshot is not None:
        restored: list[str] = []
        removed: list[str] = []
        for rel_root in _PRODUCT_SNAPSHOT_ROOTS:
            folder = root / rel_root
            if not folder.is_dir():
                continue
            for file_path in sorted(folder.rglob("*.py")):
                if file_path.is_symlink():
                    continue
                rel = file_path.relative_to(root)
                if any(part in _SKIP_DIR_PARTS for part in rel.parts):
                    continue
                rel_posix = rel.as_posix()
                if rel_posix not in snapshot:
                    file_path.unlink()
                    removed.append(rel_posix)
        for rel_posix, content in snapshot.items():
            target = (root / rel_posix).resolve()
            if not target.is_relative_to(root):
                raise ValueError(f"Snapshot path escapes repository: {rel_posix}")
            if not target.exists() or target.read_text(encoding="utf-8") != content:
                atomic_write_text(target, content)
                restored.append(rel_posix)
        return {"ok": True, "mode": "snapshot", "restored": restored, "removed": removed}

    if not has_git_head(root):
        return {
            "ok": False,
            "mode": "git",
            "error": "cannot git-rollback without HEAD commit or stage snapshot",
        }
    restore = run_git_command(
        root,
        ["restore", "--source=HEAD", "--worktree", "--", "campusflow", "tests/product"],
    )
    clean = run_git_command(root, ["clean", "-fd", "--", "campusflow", "tests/product"])
    ok = bool(
        restore is not None
        and restore.returncode == 0
        and clean is not None
        and clean.returncode == 0
    )
    return {"ok": ok, "mode": "git"}


def compute_gate_artifact_sha(
    change_id: str,
    gate: str,
    runs_root: Path | None = None,
    repo_root: Path | None = None,
) -> str:
    """Compute the canonical SHA-256 binding digest for a Human Gate."""
    cid = validate_change_id(change_id)
    normalized_gate = gate.strip().lower()
    if normalized_gate not in VALID_GATES:
        raise ValueError(f"Invalid gate {gate!r}")
    run_dir = run_dir_for(cid, runs_root)

    if normalized_gate == "requirements":
        clarification = run_dir / ARTIFACT_PO_CLARIFICATION
        target = clarification if clarification.is_file() else run_dir / ARTIFACT_CHANGE_REQUEST
        if not target.is_file():
            raise FileNotFoundError(f"Missing requirements artifact: {target}")
        return sha256_file(target)

    if normalized_gate == "plan":
        plan_path = run_dir / ARTIFACT_IMPLEMENTATION_PLAN
        if not plan_path.is_file():
            raise FileNotFoundError(f"Missing implementation plan: {plan_path}")
        return sha256_file(plan_path)

    tree_sha = current_git_tree_sha(repo_root)
    if normalized_gate == "review":
        return tree_sha

    parts = [f"TREE:{tree_sha}"]
    for name in (ARTIFACT_TRACEABILITY, ARTIFACT_FACTORY_RUN):
        artifact_path = run_dir / name
        if not artifact_path.is_file():
            raise FileNotFoundError(f"Missing release evidence artifact: {artifact_path}")
        parts.append(f"{name}:{sha256_file(artifact_path)}")
    return sha256_text("\n".join(parts))


def _verify_human_decision_file(
    run_dir: Path,
    gate: str,
    binding: dict[str, Any],
    allowed_decisions: set[str],
) -> tuple[bool, str]:
    decision_path = run_dir / human_decision_filename(gate)
    if is_symlink_or_junction(decision_path) or not decision_path.is_file():
        return False, f"missing human decision file: {decision_path.name}"
    try:
        doc = json.loads(decision_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"corrupt {decision_path.name}: {exc}"
    if not isinstance(doc, dict):
        return False, f"invalid {decision_path.name}: expected JSON object"

    history = doc.get("decision_history")
    latest = (
        history[-1]
        if isinstance(history, list) and history and isinstance(history[-1], dict)
        else doc
    )
    file_decision = latest.get("decision")
    if file_decision not in allowed_decisions or file_decision != binding.get("decision"):
        return False, f"{decision_path.name} decision {file_decision!r} disagrees with state"
    if latest.get("approved_sha256") != binding.get("approved_sha256"):
        return False, f"{decision_path.name} approved_sha256 disagrees with state binding"
    recorded_by = str(latest.get("recorded_by", "")).strip()
    if not recorded_by or "TODO" in recorded_by.upper():
        return False, f"{decision_path.name} missing valid recorded_by actor"
    return True, "ok"


def _verify_verification_json(run_dir: Path, repo_root: Path | None) -> tuple[bool, str]:
    ver_path = run_dir / ARTIFACT_VERIFICATION_JSON
    if is_symlink_or_junction(ver_path) or not ver_path.is_file():
        return False, f"missing verification artifact: {ARTIFACT_VERIFICATION_JSON}"
    try:
        ver_data = json.loads(ver_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"corrupt {ARTIFACT_VERIFICATION_JSON}: {exc}"
    if not isinstance(ver_data, dict) or ver_data.get("ok") is not True:
        return False, f"{ARTIFACT_VERIFICATION_JSON} does not confirm ok=true"
    if ver_data.get("git_tree_sha") != current_git_tree_sha(repo_root):
        return False, "code/test/contract tree changed after verification; re-verify required"
    return True, "ok"


def verify_gate_binding(
    change_id: str,
    gate: str,
    runs_root: Path | None = None,
    repo_root: Path | None = None,
) -> tuple[bool, str]:
    """Verify human gate decision, decision JSON cross-check, and SHA-256 artifact binding."""
    cid = validate_change_id(change_id)
    normalized_gate = gate.strip().lower()
    if normalized_gate not in VALID_GATES:
        return False, f"invalid gate: {gate!r}"

    try:
        state = load_state(cid, runs_root)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        return False, str(exc)

    run_dir = run_dir_for(cid, runs_root)
    decision = state["human_gates"].get(normalized_gate)
    binding = state.get("gate_bindings", {}).get(normalized_gate)
    if not isinstance(binding, dict):
        return False, f"missing gate_bindings entry for {normalized_gate}"

    if normalized_gate == "requirements":
        if decision != "APPROVED":
            return False, f"requirements gate is {decision!r}, expected 'APPROVED'"
        ok_doc, doc_reason = _verify_human_decision_file(
            run_dir, "requirements", binding, {"APPROVED"}
        )
        if not ok_doc:
            return False, doc_reason
        clarification_ref = state.get("clarification_ref")
        if clarification_ref:
            clarification_path = (run_dir / str(clarification_ref)).resolve()
            if not clarification_path.is_relative_to(run_dir) or not clarification_path.is_file():
                return False, "clarification_ref artifact is missing"
        return True, "requirements gate verified"

    if normalized_gate == "plan":
        if decision != "APPROVED" or binding.get("decision") != "APPROVED":
            return False, f"plan gate is {decision!r}, expected 'APPROVED'"
        ok_doc, doc_reason = _verify_human_decision_file(run_dir, "plan", binding, {"APPROVED"})
        if not ok_doc:
            return False, doc_reason
        plan_path = run_dir / ARTIFACT_IMPLEMENTATION_PLAN
        if not plan_path.is_file() or not plan_path.read_text(encoding="utf-8").strip():
            return False, f"missing or empty {ARTIFACT_IMPLEMENTATION_PLAN}"
        expected = binding.get("approved_sha256", "")
        actual = sha256_file(plan_path)
        if not expected or expected != actual:
            return False, "plan artifact SHA-256 mismatch; human re-approval required"
        return True, "plan gate binding verified"

    if normalized_gate == "review":
        if decision not in {"APPROVED", "MODIFIED"}:
            return False, f"review gate is {decision!r}, expected 'APPROVED' or 'MODIFIED'"
        ok_doc, doc_reason = _verify_human_decision_file(
            run_dir, "review", binding, {"APPROVED", "MODIFIED"}
        )
        if not ok_doc:
            return False, doc_reason
        if state.get("verification") != "PASS":
            return False, f"verification status is {state.get('verification')!r}, expected 'PASS'"
        ok_ver, ver_reason = _verify_verification_json(run_dir, repo_root)
        if not ok_ver:
            return False, ver_reason
        expected = binding.get("approved_sha256", "")
        actual = current_git_tree_sha(repo_root)
        if not expected or expected != actual:
            return (
                False,
                "code/test tree changed after review verification; re-verification required",
            )
        return True, "review gate binding verified"

    if decision != "APPROVED" or binding.get("decision") != "APPROVED":
        return False, f"release gate is {decision!r}, expected 'APPROVED'"
    ok_doc, doc_reason = _verify_human_decision_file(run_dir, "release", binding, {"APPROVED"})
    if not ok_doc:
        return False, doc_reason
    if state.get("verification") != "PASS":
        return False, f"verification status is {state.get('verification')!r}, expected 'PASS'"
    ok_ver, ver_reason = _verify_verification_json(run_dir, repo_root)
    if not ok_ver:
        return False, ver_reason

    required_release_artifacts = (
        ARTIFACT_INTAKE_REPORT,
        ARTIFACT_IMPLEMENTATION_PLAN,
        ARTIFACT_VERIFICATION_JSON,
        ARTIFACT_REVIEW_REPORT,
        ARTIFACT_SECURITY_REPORT,
        ARTIFACT_EVIDENCE_SUMMARY,
        ARTIFACT_TRACEABILITY,
        ARTIFACT_FACTORY_RUN,
    )
    for name in required_release_artifacts:
        artifact = run_dir / name
        if (
            is_symlink_or_junction(artifact)
            or not artifact.is_file()
            or not artifact.read_text(encoding="utf-8").strip()
        ):
            return False, f"missing or empty release artifact: {name}"

    expected = binding.get("approved_sha256", "")
    actual = compute_gate_artifact_sha(cid, "release", runs_root=runs_root, repo_root=repo_root)
    if not expected or expected != actual:
        return (
            False,
            "release evidence or tree SHA-256 mismatch; human release re-approval required",
        )
    return True, "release gate binding verified"
