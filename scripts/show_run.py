from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.secret_scanner import is_symlink_or_junction, redact_secrets  # noqa: E402
from factory_app.state import RUNS_DIR, load_state, run_dir_for, validate_change_id  # noqa: E402


def inspect_run(change_id: str, *, runs_root: Path = RUNS_DIR) -> dict[str, Any]:
    """Load factory-state.json alongside the sorted list of generated run artifacts."""
    cid = validate_change_id(change_id)
    run_dir = run_dir_for(cid, runs_root)
    state = load_state(cid, runs_root)
    artifacts = sorted(
        item.name
        for item in run_dir.iterdir()
        if item.is_file() and not is_symlink_or_junction(item)
    )
    enriched = dict(state)
    enriched["present_artifacts"] = artifacts
    return enriched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Display auditable factory state for CR-NNN.")
    parser.add_argument("change_id", help="Change Request ID (e.g. CR-001)")
    args = parser.parse_args(argv)
    try:
        payload = inspect_run(args.change_id)
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(str(exc)) from exc
    print(redact_secrets(json.dumps(payload, indent=2)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
