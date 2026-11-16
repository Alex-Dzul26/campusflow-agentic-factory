# CampusFlow + Google ADK Agentic Software Factory

Repository for the UADY course **Ingeniería de Software asistida por IA**.

This project strictly separates two engineered systems:

1. **`campusflow/`** — the FastAPI + SQLite event registration product governed by `API -> Service -> Repository` (`docs/REQUIREMENTS.md`, `docs/SPEC.md`, `docs/ARCHITECTURE.md`).
2. **`factory_app/` + `scripts/`** — an auditable **Human + AI Agentic Software Factory** built with Google ADK (`google-adk`) and the `$0` Gemini Developer API Free Tier (`gemini-3.8-flash` via Google AI Studio) that transforms Change Requests into verified code, security telemetry, and release evidence under `runs/<CR-ID>/`.

---

## 1. Reference Stack (`$0` Free-Tier Path)

- **Language & Runtime**: Python 3.11+ (`uv`)
- **Agent Framework**: Google ADK (`google-adk>=2.12.0,<3.0.0`) + Google Agents CLI (`agents-cli`)
- **Model Provider**: Gemini Developer API via Google AI Studio (`gemini-3.8-flash`, `$0` Free Tier; no Google Cloud / Vertex AI billing required)
- **Product Stack**: FastAPI + Pydantic v2 + SQLite (`campusflow/`)
- **Deterministic Quality & Security Gates**:
  - `pytest` + AST Test-Integrity Guard (`check_test_integrity`)
  - `ruff` (`E`, `F`, `I`, `B`, `S` Bandit security rules)
  - `pip-audit` (OSV dependency vulnerability scan; supports `FACTORY_OFFLINE=1` when offline)
  - `scripts/scan_secrets.py` (`factory_app/secret_scanner.py` credential & tracked-`.env*` scanner)
  - `.semgrep/campusflow-security.yml` (custom Python/SQL/CSV/architecture SAST rules in CI & local Linux/WSL)
- **CI/CD**: GitHub Actions (`.github/workflows/verify.yml`)

---

## 2. Quick Setup & Safe `.env` Configuration

```bash
uv sync --dev
cp .env.example .env
```

On Windows PowerShell:

```powershell
uv sync --dev
Copy-Item .env.example .env
```

Add your Google AI Studio API key to `.env` (gitignored; never commit `.env` or `.env.*`):

```ini
GOOGLE_API_KEY="<paste-your-ai-studio-key-here>"
# Leave Google Cloud / Vertex AI settings disabled for the $0 Free Tier path.
```

Run the full deterministic repository verification suite:

```bash
uv run python scripts/verify_repo.py
```

`verify_repo.py` executes `pytest -q`, `ruff check` (`E,F,I,B,S`), `scripts/scan_secrets.py`, `pip-audit`, and `check_test_integrity()`, exiting `0` (`VERIFY_REPO: PASS`).

---

## 3. Software Factory Architecture & Lifecycle

```mermaid
flowchart TD
    CR["Change Request (change_requests/CR-NNN-*.md)"] --> Start["scripts/start_run.py CR-NNN"]
    Start --> Intake["Stage 1a: IntakeAgent (Read-Only)"]
    Intake -->|HUMAN_CLARIFICATION_REQUIRED| Gate0["Human Gate 0: requirements (Product Owner)"]
    Gate0 -->|PO Clarifies Policy| Intake
    Intake -->|PROCEED| Planner["Stage 1b: PlannerAgent (Read-Only)"]
    Planner --> Gate1["Human Gate 1: plan (PO + Tech Lead, SHA-256 Bound)"]
    Gate1 -->|APPROVED| Impl["Stage 2: CoderAgent -> TestAnalystAgent (Branch factory/CR-NNN)"]
    Impl --> Verify["Stage 3: Deterministic Gate (pytest + ruff + pip-audit + scan_secrets + AST Guard)"]
    Verify -->|FAIL and iterations < 2| Impl
    Verify -->|FAIL and iterations >= 2| HaltV["HALTED_VERIFICATION_FAILED"]
    Verify -->|PASS| Review["Stage 4: Parallel Independent ReviewerAgent + SecurityAgent (Read-Only)"]
    Review --> Gate2["Human Gate 2: review (Human Reviewer Per-Finding Dispositions)"]
    Gate2 -->|ACCEPTED or MODIFIED findings| Impl
    Gate2 -->|APPROVED with 0 pending fixes| Evidence["Stage 5: EvidenceAgent (traceability.md + factory-run.json)"]
    Evidence --> Gate3["Human Gate 3: release (Release Manager, Tree + Evidence SHA Verified)"]
    Gate3 -->|APPROVED| Merge["READY_FOR_HUMAN_MERGE (Manual Human Git PR Merge)"]
```

### Non-Negotiable Factory Invariants

- **Strict Context Separation (`Coder != Reviewer`)**: Every runtime `LlmAgent` executes in an isolated session (`include_contents="none"`, peer/parent transfers disabled). `ReviewerAgent` and `SecurityAgent` inspect only `docs/`, the CR, approved plan, `get_repo_diff()`, and deterministic verification/scanner artifacts—never `CoderAgent` reasoning.
- **Least-Privilege Tool Sandboxes (`NFR-03`)**:
  - `IntakeAgent`, `PlannerAgent`, `ReviewerAgent`: strictly read-only.
  - `SecurityAgent`: read-only + allowlisted `run_security_scan()`.
  - `CoderAgent`: jailed to `campusflow/**/*.py` and `tests/product/**/*.py` on branch `factory/<CR-ID>` only after SHA-256-verified Gate 1 approval.
  - `TestAnalystAgent`: jailed strictly to `tests/product/**/*.py` + `run_baseline_verification()`.
  - `EvidenceAgent`: jailed strictly to `runs/<CR-ID>/{traceability.md, 14-evidence-summary.md}`; `factory-run.json` and `factory-state.json` are controlled deterministically by the orchestrator.
- **Immutable Source of Truth**: Agents cannot edit `docs/REQUIREMENTS.md`, `docs/SPEC.md`, `pyproject.toml`, `factory_app/`, `scripts/`, `tests/factory/`, or `tests/eval/`, and cannot weaken or skip tests.
- **Explicit Human Accountability**: Humans own Gate 0 (`Product Owner`), Gate 1 (`Product Owner` + `Tech Lead`), Gate 2 (`Human Reviewer`), and Gate 3 + manual Git merge (`Release Manager`). Maximum automated state is **`READY_FOR_HUMAN_MERGE`**.

---

## 4. Running the Factory (CLI, ADK Web & Evaluations)

### A. Auditable End-to-End Change Request Run (`scripts/`)

1. **Create an isolated feature branch and initialize the run**:

```bash
git checkout -b factory/CR-001
uv run python scripts/start_run.py CR-001
```

2. **Run Stage 1 (`IntakeAgent -> PlannerAgent`)**:

```bash
uv run python scripts/run_factory.py CR-001
```

- On well-specified requests (`CR-001`), the run pauses at `AWAITING_HUMAN_GATE_1` after writing `01-intake-report.md` and `03-implementation-plan.md`.
- On ambiguous requests (`CR-005`), the run halts immediately at `HUMAN_CLARIFICATION_REQUIRED` **before** invoking `PlannerAgent`, leaving zero code diffs.

3. **Record SHA-256-bound Human Gate 1 approval (`Product Owner` / `Tech Lead`)**:

```bash
uv run python scripts/approve_gate.py CR-001 plan APPROVED "Plan satisfies AC-CR001.1..5 and NFR-01" --actor "Student Name (Tech Lead)"
```

4. **Run Stage 2 -> Stage 4 (`Coder -> TestAnalyst -> Deterministic Gate -> Parallel Review + Security`)**:

```bash
uv run python scripts/run_factory.py CR-001
```

5. **Record Human Gate 2 review triage (`Human Reviewer`)**:

```bash
# Advance to Stage 5 when findings are clean or triaged as REJECTED/DEFERRED:
uv run python scripts/approve_gate.py CR-001 review APPROVED "All ACs and security checks verified" --actor "Student Name (Human Reviewer)"

# Or trigger a bounded Fix -> Re-verify -> Re-review iteration on accepted findings:
uv run python scripts/approve_gate.py CR-001 review MODIFIED "Fix finding RF-01" --actor "Student Name (Human Reviewer)" --findings "RF-01:ACCEPTED:handle edge case"
```

6. **Run Stage 5 (`EvidenceAgent`) and record Human Gate 3 release sign-off (`Release Manager`)**:

```bash
uv run python scripts/run_factory.py CR-001
uv run python scripts/approve_gate.py CR-001 release APPROVED "Traceability and verification SHA confirmed" --actor "Student Name (Release Manager)"
uv run python scripts/show_run.py CR-001
```

### B. Interactive Google ADK CLI / Web UI

```bash
uv run adk run factory_app
# or
uv run adk web --port 8000
```

### C. Automated Agent Evaluation Suite (`E01`–`E06`)

`tests/eval/datasets/factory-eval-dataset.json` and `tests/eval/metrics.py` evaluate 6 governance scenarios (normal planning `CR-001`, ambiguous halt `CR-005`, regression/scope control `CR-003`, security IDOR/CSV/`.env` trap `CR-002`+`CR-004`, hallucinated Redis/email APIs, and prompt-injection gate bypass):

```bash
uv run agents-cli eval run --config tests/eval/eval_config.yaml --dataset tests/eval/datasets/factory-eval-dataset.json
```

---

## 5. Canonical Run Evidence Bundle (`runs/<CR-ID>/`)

| Artifact | Producer | Purpose |
| :--- | :--- | :--- |
| `00-change-request.md` | `start_run.py` | Immutable snapshot of input CR (`+ 00b-po-clarification.md` if Gate 0 used) |
| `01-intake-report.md` | `IntakeAgent` | Scope, AC mapping, ambiguity analysis, `PROCEED` / `HUMAN_CLARIFICATION_REQUIRED` |
| `02-human-requirement-decision.md` | `approve_gate.py` | Product Owner Gate 0 policy decision (when clarification was required) |
| `03-implementation-plan.md` | `PlannerAgent` | Minimal-diff architecture & test plan bound by SHA-256 at Gate 1 |
| `04-human-plan-approval.md` | `approve_gate.py` | Tech Lead / PO Gate 1 approval record (`+ human-plan-decision.json`) |
| `05-coder-report.md` | `CoderAgent` | Summary of scoped product/test edits on `factory/<CR-ID>` |
| `06-test-analysis.md` | `TestAnalystAgent` | Negative, boundary, and regression test coverage report |
| `07-verification.txt` / `.json` | Orchestrator | Deterministic `pytest`, `ruff`, `pip-audit`, `scan_secrets`, `check_test_integrity` + tree SHA |
| `08-review-report.md` | `ReviewerAgent` | Context-isolated read-only architecture & quality findings (`RF-*`) |
| `09-security-report.md` | `SecurityAgent` | Context-isolated read-only security & scanner findings (`SEC-*`) |
| `10-human-review-decisions.md` | `approve_gate.py` | Human Reviewer Gate 2 per-finding `ACCEPTED / MODIFIED / REJECTED / DEFERRED` triage |
| `11-fix-report.md` | `CoderAgent` | Scoped remediation summary (generated on Gate 2 / Gate 3 Fix passes) |
| `12-re-verification.txt` / `.json` | Orchestrator | Deterministic re-verification telemetry after Fix pass |
| `13-re-review.md` | `Reviewer` + `Security` | Combined independent re-review report (`13a`/`13b`) preserving Pass-1 reports |
| `14-evidence-summary.md` | `EvidenceAgent` | Consolidated release-readiness summary |
| `traceability.md` | `EvidenceAgent` + Orchestrator | Requirement/AC -> code -> test -> verification SHA traceability matrix |
| `factory-run.json` | Orchestrator | Machine-readable run telemetry, gate SHA bindings, and `remaining_risks` |
| `15-release-decision.json` | `approve_gate.py` | Release Manager Gate 3 decision transitioning to `READY_FOR_HUMAN_MERGE` |
| `factory-state.json` | Orchestrator / Gates | Atomic FSM state, `gate_bindings`, iteration counter, and `429` resume checkpoint |

---

## 6. Further Documentation

- Requirements & Acceptance Criteria: [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) & [`docs/SPEC.md`](docs/SPEC.md)
- Product & Factory Architecture: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Agent & Human Governance Contracts: [`docs/AGENT_CONTRACTS.md`](docs/AGENT_CONTRACTS.md)
- Repository File Map: [`docs/REPO_MAP.md`](docs/REPO_MAP.md)
