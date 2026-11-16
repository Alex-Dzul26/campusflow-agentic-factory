# Architecture — CampusFlow Product & Agentic Software Factory

This repository enforces a strict architectural boundary between the **software product (`campusflow/`)** and the **Google ADK Software Factory (`factory_app/` + `scripts/`)** that evolves it.

---

## 1. Product Architecture (`campusflow/` — `NFR-01`)

```mermaid
flowchart TD
    API["campusflow/api.py — FastAPI HTTP Adapter (Routes, Pydantic Schemas, HTTP Status Mapping)"]
    SVC["campusflow/service.py — CampusFlowService (100% of Business & Authorization Policy)"]
    REPO["campusflow/repository.py — SQLiteCampusFlowRepository (Parameterized '?' SQL Persistence)"]
    DOM["campusflow/domain.py & campusflow/errors.py — Frozen Entities & Domain Exceptions"]
    DB[("SQLite Database")]

    API --> SVC
    SVC --> REPO
    REPO --> DB
    API --> DOM
    SVC --> DOM
    REPO --> DOM
```

### Product Layer Invariants
1. **Strict Dependency Direction**: `API -> Service -> Repository`.
2. **Zero Policy Leakage**: `campusflow/api.py` never implements business rules or SQL; `campusflow/repository.py` never decides business policy or capacity/authorization rules; `CampusFlowService` owns all domain invariants.
3. **Complete Product Isolation**: `campusflow/` contains **zero** imports from `factory_app/` or `scripts/` (enforced by `.semgrep/campusflow-security.yml` rule `no-campusflow-imports-factory`).

---

## 2. Software Factory Architecture (`factory_app/` + `scripts/`)

### 2.1 Unified Google ADK Entrypoint
`factory_app/agent.py` exports `root_agent = factory_orchestrator` (`FactoryOrchestratorAgent(BaseAgent)` in `factory_app/workflows.py`) wrapped in `App(root_agent=root_agent, name="factory_app")`. Using a deterministic Python `BaseAgent` subclass as the single ADK root guarantees identical governance across:
- **Auditable CLI Execution (`scripts/run_factory.py <CR-ID>`)**: Reads `runs/<CR-ID>/factory-state.json` inside an in-process `cli_execution_context` (`ContextVar` immune to `session.state` spoofing), executes **one bounded stage segment** up to the next deterministic stop or Human Gate, writes artifacts atomically (`tempfile` + `os.fsync` + `os.replace`), and exits cleanly.
- **Interactive & Evaluation Execution (`adk run`, `adk web`, `agents-cli eval`)**: Executes read-only `IntakeAgent`, enforces the Python `IntakeReport` ambiguity stop (`HUMAN_CLARIFICATION_REQUIRED` halts immediately before `PlannerAgent`), runs read-only `PlannerAgent`, and stops at `AWAITING_HUMAN_GATE_1` without exposing write tools.

```mermaid
flowchart LR
    subgraph Stage1["Stage 1: Read-Only Triage & Planning"]
        I["IntakeAgent"] -->|PROCEED| P["PlannerAgent"]
    end
    I -->|HUMAN_CLARIFICATION_REQUIRED| G0["Gate 0: requirements (PO)"]
    G0 -->|00b-po-clarification.md| I
    P --> G1["Gate 1: plan (PO + TL, SHA-256)"]
    subgraph Stage2["Stage 2: Bounded Scoped Implementation"]
        C["CoderAgent (campusflow + tests/product)"] --> T["TestAnalystAgent (tests/product)"]
    end
    G1 -->|APPROVED + Branch factory/CR-NNN| C
    T --> V["Stage 3: Deterministic Gate (0 LLM Tokens)"]
    V -->|FAIL and iter < 2| C
    subgraph Stage4["Stage 4: Parallel Context-Isolated Audit"]
        R["ReviewerAgent (Read-Only)"]
        S["SecurityAgent (Read-Only + Scanners)"]
    end
    V -->|PASS + Tree SHA| R
    V -->|PASS + Tree SHA| S
    R --> G2["Gate 2: review (HR Per-Finding Triage)"]
    S --> G2
    G2 -->|ACCEPTED / MODIFIED and iter < 2| C
    G2 -->|APPROVED| E["Stage 5: EvidenceAgent"]
    E --> G3["Gate 3: release (RM, SHA Verified)"]
    G3 -->|APPROVED| M["READY_FOR_HUMAN_MERGE"]
```

---

## 3. Non-Bypassable Human Gates & Cryptographic State Binding (`factory_app/state.py`)

`scripts/approve_gate.py` enforces state preconditions and cryptographic SHA-256 bindings (`gate_bindings`) in pure Python (`MAX_FIX_ITERATIONS = 2`):

1. **Gate 0 (`requirements` — Conditional)**: Triggered when `IntakeAgent` or `PlannerAgent` returns `HUMAN_CLARIFICATION_REQUIRED` (e.g., `CR-005`). Product Owner approval records `02-human-requirement-decision.md` and `00b-po-clarification.md`, refreshes `00-change-request.md`, and re-enters `INTAKE_PENDING`.
2. **Gate 1 (`plan` — Mandatory)**: Valid only in `AWAITING_HUMAN_GATE_1` with non-empty `03-implementation-plan.md`. Records `sha256(03-implementation-plan.md)`. `FactoryOrchestratorAgent` and `authorized_write_context` re-verify this hash before any code write—post-approval edits to the plan automatically invalidate Gate 1.
3. **Gate 2 (`review` — Mandatory)**: Valid only in `AWAITING_HUMAN_GATE_2` when `07-verification.json` confirms `ok == true` and its `git_tree_sha` matches `current_git_tree_sha()` (`HEAD^{tree}` + `campusflow/` + `tests/product/` + immutable `docs/REQUIREMENTS.md`, `docs/SPEC.md`, `pyproject.toml`).
   - Supports per-finding dispositions (`--findings "RF-01:ACCEPTED,SEC-01:MODIFIED:note,RF-02:REJECTED:reason,RF-03:DEFERRED:note"`) stored in an append-only `decision_history` (`human-review-decision.json` + `10-human-review-decisions.md`).
   - Any `ACCEPTED` or `MODIFIED` finding increments `iterations` and transitions to `FIX_PENDING`, passing **only** filtered `ACCEPTED`/`MODIFIED` items into `CoderAgent -> TestAnalystAgent -> Re-verification (12-*) -> Parallel Re-review (13-*) -> Gate 2` while preserving Pass-1 reports (`05`, `08`, `09`).
   - Unresolved `MUST FIX` findings cannot be silently bypassed on `APPROVED` unless each active `MUST FIX` ID is explicitly `REJECTED` with a written rationale or `--override-must-fix` is supplied. `DEFERRED` items carry forward automatically into `factory-run.json["remaining_risks"]`.
4. **Gate 3 (`release` — Mandatory)**: Valid only in `AWAITING_HUMAN_GATE_3` when `01`, `03`, `07` (`ok == true` + matching `git_tree_sha`), `08`, `09`, `14-evidence-summary.md`, `traceability.md`, and `factory-run.json` all exist and match the composite release SHA-256. Writes `15-release-decision.json` and transitions to **`READY_FOR_HUMAN_MERGE`** (never executes `git merge`).

---

## 4. Context Isolation, Sandbox Security & `$0` Quota Resilience

- **Structural Review Independence (`Coder != Reviewer`)**: Every `LlmAgent` is constructed via `_make_isolated_agent` (`factory_app/agents.py`) with `include_contents="none"`, `disallow_transfer_to_parent=True`, `disallow_transfer_to_peers=True`, and static `instruction` prompts (`factory_app/prompts.py`). All dynamic inputs are passed in user-turn `<untrusted_artifact>` blocks with case-insensitive/nested tag-breakout escaping (`factory_app/contracts.py`), and `parse_intake_report` / `parse_review_verdict` fail closed (`HUMAN_CLARIFICATION_REQUIRED` / `MUST_FIX`).
- **Filesystem, Symlink & AST Test-Integrity Guards (`factory_app/tools.py`)**:
  - Rejects null bytes, `..`, hidden dotfiles (`.env*`, `.git`), cache dirs, and symlinks/NTFS junctions (`is_symlink_or_junction`) *before* and *after* `Path.resolve()`, enforcing `resolved.is_relative_to(repo_root)`.
  - Requires active git branch `factory/CR-NNN` (blocking `main`, `master`, wrong CR branches, and detached `HEAD`) for all Stage 2 writes.
  - `check_test_integrity()` parses `tests/product/test_*.py` via `ast.parse`, verifying `>= 8` product tests, `>= 1` assertion/`pytest.raises` per test, zero added `skip`/`xfail`/`importorskip` markers, immutable `tests/factory/` & `tests/eval/` during CR runs, and untouched `tests/product/test_known_gaps.py` outside `CR-003`.
- **Secret Scrubbing & `$0` Deterministic Scanners (`factory_app/secret_scanner.py`)**:
  - Subprocesses (`pytest`, `ruff`, `pip-audit`, `semgrep`, `git`) execute with `shell=False`, `sys.executable`, and `scrubbed_subprocess_env()` stripping `GOOGLE_API_KEY`, `GEMINI_API_KEY`, and `*_SECRET`/`*_TOKEN`/`*_KEY` variables, plus `redact_secrets()` on all captured logs and persisted `runs/` artifacts.
  - Deterministic Stage 3 failure blocks Stage 4 LLM reviews (`0` review tokens spent on broken builds).
- **Gemini Free-Tier `429` Resilience**:
  - Core contracts (`REQUIREMENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, `pyproject.toml`, compact file manifest ~1,200 tokens) are pre-loaded into stage prompts to avoid multi-turn file-reading overhead without full-repo dumps.
  - `HttpRetryOptions` retries transient HTTP `429`/`5xx` with exponential backoff + jitter; if quota exhausts mid-Stage 2, `rollback_product_worktree()` restores `campusflow/` and `tests/product/` to the pre-stage snapshot before saving `PAUSED_QUOTA_429`, while Stage 4 checkpoints `ReviewerAgent` and `SecurityAgent` independently by `git_tree_sha` so resuming retries only the unfinished branch.
