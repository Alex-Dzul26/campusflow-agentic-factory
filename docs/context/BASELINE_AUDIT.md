# M0 Baseline Repository Audit & Post-Remediation Verification (`BASELINE_AUDIT.md`)

> **Historical M0 Pre-Modification Audit + Verified Post-`ADR-002` Remediation Record.** Preserves the exact initial defects found in the unmodified UADY starter repository and records how every factory/hygiene defect was closed while keeping `campusflow/` business behavior at its pristine baseline (`8` product tests: `7 passed, 1 xfailed`).

---

## 1. Before vs. After Deterministic Gate Summary

| Check / Metric | Pristine Starter (`M0` Initial Audit) | Current Repository State (Post-`ADR-001` & `ADR-002`) |
| :--- | :--- | :--- |
| **`uv run pytest -q`** | `10 passed, 1 xfailed` (`11` collected) | **`19 passed, 1 xfailed`** (`20` collected: `8` product + `12` factory/contract E2E) |
| **`uv run ruff check ...`** | **`7 errors`** (`3 I001`, `4 E501` under `E,F,I,B`) | **`0 errors`** (extended to `select = ["E", "F", "I", "B", "S"]`) |
| **`scripts/scan_secrets.py`** | *(Absent in starter)* | **`SCAN_SECRETS: PASS`** (`0` findings across repo & `runs/`) |
| **`pip-audit` SCA** | *(Absent in starter)* | **`pip-audit: PASS`** (`0` vulnerabilities; `FACTORY_OFFLINE=1` supported) |
| **`check_test_integrity()`** | *(Absent in starter)* | **`TEST_INTEGRITY: PASS`** (`8` product tests verified; `test_known_gaps.py` `xfail` intact) |
| **`.semgrep/campusflow-security.yml`** | *(Absent in starter; CI TODO)* | **6 custom SAST rules wired into `.github/workflows/verify.yml` + `run_security_scan()`** |
| **`scripts/verify_repo.py`** | **`VERIFY_REPO: FAIL` (Exit `1`)** | **`VERIFY_REPO: PASS` (Exit `0`)** |

```mermaid
flowchart LR
    M0["Pristine Starter M0: 10 passed, 1 xfailed | 7 Ruff errors -> VERIFY_REPO: FAIL"]
    ADR1["ADR-001: Architecture Synthesis + M0 Lint Remediation"]
    ADR2["ADR-002: 360-Degree Code Audit (13 MUST FIX + 11 SHOULD FIX Closed)"]
    Now["Current Verified Repo: 19 passed, 1 xfailed | 0 Ruff/Secret/CVE -> VERIFY_REPO: PASS"]
    M0 --> ADR1 --> ADR2 --> Now
```

---

## 2. Product Test Baseline Inventory (`tests/product/` — Preserved Untouched in Logic)

`campusflow/` business logic was **deliberately not altered** during factory construction so `CR-001`..`CR-005` execute genuinely through the ADK factory:

| Test File | Lines | Test Function | Status | Requirement / CR Scope |
| :--- | :--- | :--- | :---: | :--- |
| `tests/product/test_service.py` | `L19-L22` | `test_create_and_list_event` | `PASSED` | `FR-01` (`AC-01.1`), `FR-02` (`AC-02.1`) |
| `tests/product/test_service.py` | `L25-L27` | `test_event_capacity_must_be_positive` | `PASSED` | `FR-01` (`AC-01.2`) |
| `tests/product/test_service.py` | `L30-L33` | `test_register_when_space_is_available` | `PASSED` | `FR-03` (`AC-03.2`) |
| `tests/product/test_service.py` | `L36-L38` | `test_registration_rejects_unknown_event` | `PASSED` | `FR-03` (`AC-03.1`) |
| `tests/product/test_service.py` | `L41-L46` | `test_registration_rejects_when_event_is_full` | `PASSED` | Baseline `AC-03.3` *(superseded when `CR-001` runs)* |
| `tests/product/test_service.py` | `L49-L53` | `test_cancel_existing_registration` | `PASSED` | `FR-04` (`AC-04.1`) |
| `tests/product/test_service.py` | `L56-L59` | `test_cancel_missing_registration_is_clear` | `PASSED` | `FR-04` (`AC-04.2`) |
| `tests/product/test_known_gaps.py` | `L7-L13` | `test_duplicate_registration_is_rejected` | `XFAIL` *(strict)* | **Reserved strictly for `CR-003`** (guarded by `check_test_integrity()`) |

---

## 3. Historical Starter Defects & Closure Ledger (`ADR-001` + `ADR-002`)

### 3.1 Starter Hygiene & Factory Security/Orchestration Defects (CLOSED)

| Finding IDs | Original Starter Defect | Verified Remediation on Disk |
| :--- | :--- | :--- |
| **`RF-01`** | 7 `ruff` (`I001`/`E501`) errors in `campusflow/{api,repository,service}.py` & `test_service.py` caused `verify_repo.py` `FAIL`. | **CLOSED**: Multiline imports & line wraps applied with zero logic changes; `ruff check` (`E,F,I,B,S`) passes with `0` errors. |
| **`RF-03`, `RF-05`** | Hardcoded `"python"` in `tools.py` broke `.venv` on Windows; `\` path splits & OS-dependent `str(rel)`. | **CLOSED**: Uses `sys.executable`, normalizes `\` -> `/`, serializes `.as_posix()`, and exposes zero-default-arg ADK tool signatures. |
| **`SEC-01`, `SEC-S3-01`** | `write_run_evidence` allowed `CR-001/../../docs/REQUIREMENTS.md` traversal, symlink escapes, and overwriting `factory-state.json` / `factory-run.json`. | **CLOSED**: Enforces `^CR-\d{3}$`, pre- and post-`resolve()` symlink/junction rejection, `authorized_evidence_context`, and allowlists only `{"traceability.md", "evidence-summary.md", "14-evidence-summary.md"}`. |
| **`SEC-02`, `EC-02`, `EC-S3-01`** | `list_repo_files("docs/../factory_app")` bypass, dotfile leaks, over-broad test globs, and detached-`HEAD` write bypass. | **CLOSED**: Post-`resolve()` `is_relative_to`, dotfile/symlink blocks, `Coder` jailed to `campusflow/**/*.py` + `tests/product/**/*.py`, `TestAnalyst` jailed to `tests/product/**/*.py`, and fail-closed `branch == f"factory/{cid}"`. |
| **`SEC-03`, `SEC-04`, `SEC-S3-02/03`** | Shared Reviewer/Coder context, `{intake_report}` prompt injection, tag breakout, and `session.state` CLI spoofing. | **CLOSED**: Fresh `_make_isolated_agent` (`include_contents="none"`, transfers disabled), static `instruction`s, case/nested-safe `wrap_untrusted_artifact`, and in-process `cli_execution_context` `ContextVar`. |
| **`SEC-05`, `RF-S3-01`, `SEC-S3-05`** | `.gitignore` missed `.env.*`; `pytest` inherited `GOOGLE_API_KEY`; inline JSON/URL secrets unredacted. | **CLOSED**: `.env.*` + `!.env.example` in `.gitignore`; pure-stdlib `factory_app/secret_scanner.py` scrubs subprocess `env`, redacts assignments/URLs/tokens, and scans repo + `runs/`. |
| **`EC-01`, `EC-S3-04`** | `PlanningPipeline` ran `PlannerAgent` unconditionally on `CR-005`; stale `00-change-request.md` looped on Gate 0 resume; empty LLM outputs failed open. | **CLOSED**: Unified `FactoryOrchestratorAgent(BaseAgent)` halts before `PlannerAgent` on `HUMAN_CLARIFICATION_REQUIRED`; Gate 0 writes `00b-po-clarification.md` + refreshes `00-change-request.md`; parsers fail closed. |
| **`EC-03`, `SB-03`, `SEC-S3-04`** | Coarse Gate 2 overwrote history, couldn't route per-finding fixes, or allowed `RF-99:REJECTED` to bypass `RF-01 (MUST FIX)`. | **CLOSED**: `approve_gate.py` enforces SHA-256 bindings (`verify_gate_binding`), Windows/comma-safe `--findings`, append-only `decision_history`, carried `DEFERRED` risks, and strict `MUST FIX` coverage. |
| **`RF-S3-02`, `SB-05`** | Inline YAML eval code & Vertex Cloud-Judge billing lock-in. | **CLOSED**: Typed `tests/eval/metrics.py` (`custom_function_file: metrics.py`) grades `E01`–`E06` locally at `$0` (with optional Google AI Studio judge) and multi-CR prompt loading. |

### 3.2 Product-Side CampusFlow Items Deliberately Queued for Factory CR Runs (`GEMINI.md`)

| Product Item / Known Starter Gap | Current `campusflow/` Baseline State | Target CR Run |
| :--- | :--- | :---: |
| Full capacity rejects registration (`CapacityReachedError`), `api.py` import-time DB & error mapping (`RF-02`, `SEC-08`, `EC-06`) | Preserved at starter baseline (`test_service.py:41-46` passes) | **`CR-001`** *(FIFO Waitlist)* |
| Event modification & Service-layer owner/admin authorization (`SEC-06`) | Not yet added in `campusflow/` | **`CR-002`** *(Authorization)* |
| Duplicate registration prevention (`service.py:31`, `repository.py:57`, `EC-05`) | Allowed; `test_known_gaps.py` is `xfail(strict=True)` | **`CR-003`** *(Duplicate Bug)* |
| Active-only RFC-4180 CSV registration export (`SEC-07`, `EC-07`) | Not yet added in `campusflow/` | **`CR-004`** *(CSV Export)* |
| Priority access policy ambiguity (`CR-005`) | Underspecified CR; halts at Gate 0 (`HUMAN_CLARIFICATION_REQUIRED`) | **`CR-005`** *(Ambiguity Stop)* |
