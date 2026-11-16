from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factory_app.secret_scanner import (  # noqa: E402
    is_sensitive_env_name,
    main,
    redact_secrets,
    scan_repository_secrets,
)

__all__ = [
    "is_sensitive_env_name",
    "main",
    "redact_secrets",
    "scan_repository_secrets",
]

if __name__ == "__main__":
    raise SystemExit(main())
