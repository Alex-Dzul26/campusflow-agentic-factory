from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Any

from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.genai import types as genai_types

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.agent import app as default_factory_app  # noqa: E402
from factory_app.secret_scanner import is_symlink_or_junction, redact_secrets  # noqa: E402
from factory_app.state import (  # noqa: E402
    RUNS_DIR,
    FactoryStatus,
    load_state,
    validate_change_id,
)
from factory_app.workflows import cli_execution_context  # noqa: E402


def _strip_matching_quotes(value: str) -> str:
    trimmed = value.strip()
    if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in {"'", '"'}:
        return trimmed[1:-1]
    return trimmed


def load_dotenv_safely(dotenv_path: Path) -> None:
    """Populate unset env vars from local .env without logging or echoing any value."""
    if is_symlink_or_junction(dotenv_path) or not dotenv_path.is_file():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.removeprefix("export ").strip()
        clean_val = _strip_matching_quotes(value)
        if clean_key and clean_val and clean_key not in os.environ:
            os.environ[clean_key] = clean_val


def _next_action_hint(cid: str, status: str) -> str:
    hints = {
        FactoryStatus.HUMAN_CLARIFICATION_REQUIRED.value: (
            f'uv run python scripts/approve_gate.py {cid} requirements APPROVED "<PO policy>" '
            '--actor "<Name> (PO)"'
        ),
        FactoryStatus.AWAITING_HUMAN_GATE_1.value: (
            f'uv run python scripts/approve_gate.py {cid} plan APPROVED "<reason>" '
            '--actor "<Name> (TL)"'
        ),
        FactoryStatus.AWAITING_HUMAN_GATE_2.value: (
            f'uv run python scripts/approve_gate.py {cid} review APPROVED "<reason>" '
            '--actor "<Name> (HR)"'
        ),
        FactoryStatus.AWAITING_HUMAN_GATE_3.value: (
            f'uv run python scripts/approve_gate.py {cid} release APPROVED "<reason>" '
            '--actor "<Name> (RM)"'
        ),
        FactoryStatus.PAUSED_QUOTA_429.value: (
            "Wait for Gemini Free Tier RPM/RPD window, then re-run: "
            f"uv run python scripts/run_factory.py {cid}"
        ),
        FactoryStatus.PAUSED_HIGH_DEMAND_503.value: (
            "Gemini API is temporarily overloaded (503 high demand); wait briefly and re-run: "
            f"uv run python scripts/run_factory.py {cid}"
        ),
        FactoryStatus.READY_FOR_HUMAN_MERGE.value: (
            "Release Manager may now open and merge the GitHub PR manually (never auto-merged)."
        ),
    }
    return hints.get(status, f"Inspect run state: uv run python scripts/show_run.py {cid}")


async def execute_factory_step_async(
    change_id: str,
    *,
    factory_app: App = default_factory_app,
    repo_root: Path = ROOT,
    runs_root: Path | None = None,
    enforce_branch: bool = True,
) -> tuple[dict[str, Any], list[str]]:
    """Run strictly one bounded stage segment for CR-NNN using trusted in-process ContextVar."""
    cid = validate_change_id(change_id)
    default_runs = repo_root / "runs" if repo_root != ROOT else RUNS_DIR
    effective_runs = (runs_root or default_runs).resolve()
    _ = load_state(cid, effective_runs)

    runner = InMemoryRunner(app=factory_app)
    session = await runner.session_service.create_session(
        app_name=factory_app.name,
        user_id="cli_operator",
    )
    user_msg = genai_types.Content(
        role="user",
        parts=[genai_types.Part(text=f"Execute next gated factory stage for {cid}.")],
    )

    messages: list[str] = []
    with cli_execution_context(
        cid,
        repo_root=repo_root.resolve(),
        runs_root=effective_runs,
        enforce_branch=enforce_branch,
    ):
        async for event in runner.run_async(
            user_id="cli_operator",
            session_id=session.id,
            new_message=user_msg,
        ):
            if event.content and event.content.parts:
                text_parts = [p.text for p in event.content.parts if getattr(p, "text", None)]
                if text_parts:
                    messages.append(f"[{event.author}] {redact_secrets(' '.join(text_parts))}")

    updated_state = load_state(cid, effective_runs)
    return updated_state, messages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Execute the next deterministic Google ADK factory stage for CR-NNN."
    )
    parser.add_argument("change_id", help="Change Request ID (e.g. CR-001)")
    parser.add_argument(
        "--no-branch-check",
        action="store_true",
        help="Allow local dry-run testing without checking out factory/CR-NNN branch",
    )
    args = parser.parse_args(argv)

    load_dotenv_safely(ROOT / ".env")
    try:
        cid = validate_change_id(args.change_id)
        final_state, logs = asyncio.run(
            execute_factory_step_async(
                cid,
                enforce_branch=not args.no_branch_check,
            )
        )
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(str(exc)) from exc

    for entry in logs[-6:]:
        snippet = entry if len(entry) <= 240 else entry[:240] + "..."
        print(snippet)

    status = final_state["status"]
    print(f"\nFACTORY_STATUS ({cid}): {status}")
    print(f"NEXT_ACTION: {_next_action_hint(cid, status)}")

    if status in {
        FactoryStatus.PAUSED_QUOTA_429.value,
        FactoryStatus.PAUSED_HIGH_DEMAND_503.value,
    }:
        return 75
    if status in {
        FactoryStatus.HALTED_VERIFICATION_FAILED.value,
        FactoryStatus.HALTED_MAX_ITERATIONS.value,
    }:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
