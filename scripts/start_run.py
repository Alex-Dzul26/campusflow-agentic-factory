from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.secret_scanner import redact_secrets  # noqa: E402
from factory_app.state import (  # noqa: E402
    ARTIFACT_CHANGE_REQUEST,
    RUNS_DIR,
    atomic_write_text,
    create_initial_state,
    run_dir_for,
    save_state,
    validate_change_id,
)


def find_change_request(change_id: str, repo_root: Path = ROOT) -> Path:
    """Locate the unique Change Request markdown file for CR-NNN."""
    cid = validate_change_id(change_id)
    cr_dir = repo_root / "change_requests"
    matches = sorted(cr_dir.glob(f"{cid}-*.md"))
    if len(matches) != 1:
        raise FileNotFoundError(
            f"Expected exactly one Change Request for {cid} under {cr_dir}; found {len(matches)}"
        )
    return matches[0]


def start_run(
    change_id: str,
    *,
    repo_root: Path = ROOT,
    runs_root: Path | None = None,
) -> Path:
    """Initialize runs/<CR-ID>/00-change-request.md and atomic factory-state.json."""
    cid = validate_change_id(change_id)
    default_runs = repo_root / "runs" if repo_root != ROOT else RUNS_DIR
    effective_runs = (runs_root or default_runs).resolve()
    source = find_change_request(cid, repo_root=repo_root)
    run_dir = run_dir_for(cid, effective_runs)
    if run_dir.exists():
        raise FileExistsError(f"Run already exists: {run_dir}")

    run_dir.mkdir(parents=True, exist_ok=False)
    cr_content = redact_secrets(source.read_text(encoding="utf-8"))
    atomic_write_text(run_dir / ARTIFACT_CHANGE_REQUEST, cr_content)
    initial_state = create_initial_state(cid)
    save_state(cid, initial_state, effective_runs)
    return run_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize an auditable CampusFlow factory run.")
    parser.add_argument("change_id", help="Change Request identifier (e.g. CR-001)")
    args = parser.parse_args(argv)
    try:
        run_dir = start_run(args.change_id)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Created {run_dir.relative_to(ROOT.resolve()).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
