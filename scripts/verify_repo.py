from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.secret_scanner import redact_secrets, scrubbed_subprocess_env  # noqa: E402
from factory_app.tools import check_test_integrity, run_pip_audit_command  # noqa: E402

COMMANDS = [
    [sys.executable, "-m", "pytest", "-q"],
    [sys.executable, "-m", "ruff", "check", "campusflow", "tests", "factory_app", "scripts"],
    [sys.executable, "scripts/scan_secrets.py"],
]


def main() -> int:
    """Run all deterministic repository verification gates."""
    env = scrubbed_subprocess_env()
    failed = False

    for command in COMMANDS:
        print(f"\n$ {' '.join(command)}", flush=True)
        result = subprocess.run(  # noqa: S603 - fixed verification argv
            command,
            cwd=ROOT,
            env=env,
            check=False,
        )
        failed = failed or result.returncode != 0

    print("\n$ run_pip_audit_command()", flush=True)
    audit = run_pip_audit_command(ROOT)
    if audit["status"] == "SKIPPED_OFFLINE_MODE":
        print("pip-audit: SKIPPED_OFFLINE_MODE (FACTORY_OFFLINE=1)", flush=True)
    elif audit["ok"]:
        print(
            f"pip-audit: PASS ({audit['package_count']} packages scanned, "
            f"{audit['vulnerability_count']} vulnerabilities)",
            flush=True,
        )
    else:
        print(redact_secrets(audit["stdout"]), flush=True)
        if audit["stderr"]:
            print(redact_secrets(audit["stderr"]), flush=True)
        failed = True

    print("\n$ check_test_integrity()", flush=True)
    integrity = check_test_integrity(repo_root=ROOT)
    if integrity["ok"]:
        print(
            f"TEST_INTEGRITY: PASS ({integrity['product_test_count']} product tests verified)",
            flush=True,
        )
    else:
        print(f"TEST_INTEGRITY: FAIL ({'; '.join(integrity['errors'])})", flush=True)
        failed = True

    print("\nVERIFY_REPO:", "FAIL" if failed else "PASS", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
