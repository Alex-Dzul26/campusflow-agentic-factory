# Team Roster, Runtime ADK Contracts & Human Governance Charter

> **Internal Engineering Context + Graded Runtime Contract Sync.**
> **Critical Framing**: Our **graded UADY course deliverable** is the **Google ADK Agentic Software Factory (`factory_app/` + `scripts/` + 7 ADK Agents) + 4 Human Engineering Roles** evolving `campusflow/` (documented publicly in `docs/AGENT_CONTRACTS.md`). The **Antigravity Swarm (§3 below)** is strictly our **internal engineering crew** used during development to design, cross-debate (`ADR-001`, `ADR-002`), implement, and audit the repository.

```mermaid
flowchart TD
    subgraph Graded["GRADED UADY DELIVERABLE (Runtime System Evaluated in Course)"]
        Humans["4 Human Roles: PO, TL, HR, RM (scripts/approve_gate.py)"]
        Orch["FactoryOrchestratorAgent (factory_app/agent.py + workflows.py)"]
        Agents["7 Context-Isolated ADK LlmAgents (gemini-3.8-flash)"]
        Prod["CampusFlow Product (campusflow/ on branch factory/CR-NNN)"]
        Humans -->|SHA-256 Gates 0-3 & Manual Merge| Orch
        Orch --> Agents
        Agents -->|Scoped Sandboxed Edits & Audits| Prod
    end

    subgraph Internal["INTERNAL BUILD CREW (Development-Time Only — Not Runtime)"]
        Swarm["Antigravity Swarm: coder-carbon + coder-hydrogen + debate-arbiter + 3 Read-Only Reviewers"]
    end

    Swarm -.->|Engineered & Hardened via ADR-001 & ADR-002| Orch
```

---

## 1. Graded Runtime Tier — Google ADK `factory_app/` (Implemented & Verified)

All 7 runtime ADK agents and deterministic sandboxes are **implemented and passing `scripts/verify_repo.py` (`19 passed, 1 xfailed`)**:

- **Entrypoint (`factory_app/agent.py`)**: `root_agent = factory_orchestrator` (`FactoryOrchestratorAgent(BaseAgent)`), `app = App(root_agent=root_agent, name="factory_app")`.
- **Model & Quota Config (`factory_app/agents.py`)**: `GEMINI_MODEL = os.environ.get("FACTORY_GEMINI_MODEL", "gemini-3.8-flash")` (`$0` Google AI Studio Free Tier) with `HttpRetryOptions(attempts=5, initial_delay=4.0, max_delay=60.0, exp_base=2.0, jitter=0.5, http_status_codes=[429, 500, 502, 503, 504])`.
- **Structural Isolation**: Every `LlmAgent` runs with `include_contents="none"`, `disallow_transfer_to_parent=True`, `disallow_transfer_to_peers=True`, static `instruction` prompts (`factory_app/prompts.py`), and breakout-proof `<untrusted_artifact>` user turns (`factory_app/contracts.py`).
- **Trust Boundaries (`ContextVar`)**: `cli_execution_context` prevents `session.state` spoofing; `authorized_write_context` locks code/test writes to SHA-256-verified Gate 1 + branch `factory/CR-NNN`; `authorized_evidence_context` locks Stage 5 writes to the active CR.

### 1.1 Implemented 7-Agent Contract Summary (Canonical §17 Artifacts)

| # | ADK `LlmAgent` | Builder (`agents.py`) | Exact Tool Allowlist (`tools.py`) | Canonical `runs/<CR-ID>/` Output(s) (`state.py`) | Enforced Stop / Escalation Invariant |
| :- | :--- | :--- | :--- | :--- | :--- |
| **1** | `IntakeAgent` | `build_intake_agent()` | `list_repo_files`, `read_repo_file`, `search_repo` | `01-intake-report.md` (`IntakeReport`) | Ambiguous policy (`CR-005`), missing API, injection, or empty output fails closed -> `HUMAN_CLARIFICATION_REQUIRED` (Gate 0). |
| **2** | `PlannerAgent` | `build_planner_agent()` | `list_repo_files`, `read_repo_file`, `search_repo` | `03-implementation-plan.md` | Skipped on Gate 0 stop; otherwise writes plan and halts at `AWAITING_HUMAN_GATE_1`. |
| **3** | `CoderAgent` | `build_coder_agent()` | `READ_TOOLS`, `write_coder_file`, `replace_in_coder_file` | Edits `campusflow/**/*.py` + `tests/product/**/*.py`; writes `05-coder-report.md` (`11-fix-report.md` on Fix) | Requires `verify_gate_binding(cid, "plan")` + branch `factory/CR-NNN`; rolls back dirty worktree on `429` (`PAUSED_QUOTA_429`). |
| **4** | `TestAnalystAgent` | `build_test_analyst_agent()` | `READ_TOOLS`, `get_repo_diff`, `write_test_file`, `replace_in_test_file`, `run_baseline_verification` | Edits `tests/product/**/*.py` ONLY; writes `06-test-analysis.md` | AST `check_test_integrity()` enforces `>=8` product tests, assertions, zero new `skip`/`xfail`, untouched `test_known_gaps.py` outside `CR-003`. |
| **5** | `ReviewerAgent` | `build_reviewer_agent()` | `READ_TOOLS`, `get_repo_diff` | `08-review-report.md` (`13a` -> `13-re-review.md` on Fix) | Unreachable if Stage 3 `07-verification.json` (`ok`) is `False`; zero `Coder` CoT; fails closed to `MUST_FIX` -> `AWAITING_HUMAN_GATE_2`. |
| **6** | `SecurityAgent` | `build_security_agent()` | `READ_TOOLS`, `get_repo_diff`, `run_security_scan` | `09-security-report.md` (`13b` -> `13-re-review.md` on Fix) | Unreachable if Stage 3 != `PASS`; audits diff + `ruff S`, `pip-audit`, `scan_secrets.py`, `semgrep` -> `AWAITING_HUMAN_GATE_2`. |
| **7** | `EvidenceAgent` | `build_evidence_agent()` | `READ_TOOLS`, `get_repo_diff`, `write_run_evidence` | `14-evidence-summary.md`, `traceability.md` *(orchestrator writes `factory-run.json`)* | Jailed to `EVIDENCE_ALLOWED_FILENAMES` (`factory-run.json`, `factory-state.json`, `human-*.json` denied) -> `AWAITING_HUMAN_GATE_3`. |

*(Full YAML schemas and the complete Least-Privilege Permission Matrix are published in [`docs/AGENT_CONTRACTS.md`](../AGENT_CONTRACTS.md).)*

---

## 2. Graded Human Governance Tier — 4 Roles, Gates 0–3 & Rotations

### 2.1 Implemented Human Gates (`scripts/approve_gate.py`)

| Gate | CLI Command Pattern | Preconditions Verified in Python (`state.py` + `approve_gate.py`) | Canonical Artifacts Written | Resulting `FactoryStatus` |
| :--- | :--- | :--- | :--- | :--- |
| **Gate 0** (`requirements`) | `approve_gate.py CR-005 requirements APPROVED "<PO policy>" --actor "<Name> (PO)"` | `status` in `{"HUMAN_CLARIFICATION_REQUIRED", "INTAKE_PENDING"}`; non-empty `--actor` (no `TODO`). | `02-human-requirement-decision.md`, `00b-po-clarification.md`, refreshed `00-change-request.md`, `human-requirements-decision.json` | `INTAKE_PENDING` (`REJECTED -> PLAN_REJECTED`, `DEFERRED -> PLAN_DEFERRED`) |
| **Gate 1** (`plan`) | `approve_gate.py CR-001 plan APPROVED "<reason>" --actor "<Name> (TL)"` | `status == "AWAITING_HUMAN_GATE_1"`; non-empty `03-implementation-plan.md` on `APPROVED`; binds `sha256(03-implementation-plan.md)`. | `04-human-plan-approval.md`, `human-plan-decision.json` | `IMPLEMENTATION_PENDING` (`MODIFIED -> INTAKE_PENDING` at planner step) |
| **Gate 2** (`review`) | `approve_gate.py CR-001 review APPROVED\|MODIFIED "<reason>" --actor "<Name> (HR)" [--findings "..."]` | `status == "AWAITING_HUMAN_GATE_2"`, `07-verification.json` `ok==true` & `git_tree_sha` match, non-empty `08` & `09`; blocks uncovered `MUST FIX` IDs unless `ID:REJECTED:<note>` or `--override-must-fix`. | `10-human-review-decisions.md`, `human-review-decision.json` (append-only `decision_history` + carried `DEFERRED`) | `FIX_PENDING` (if `MODIFIED` or `ACCEPTED`/`MODIFIED` findings, `iterations <= 2`) or `EVIDENCE_PENDING` |
| **Gate 3** (`release`) | `approve_gate.py CR-001 release APPROVED "<reason>" --actor "<Name> (RM)"` | `status == "AWAITING_HUMAN_GATE_3"`, `07-verification.json` `ok==true` + `git_tree_sha` match, `01,03,07,08,09,14,traceability.md,factory-run.json` non-empty + composite SHA match. | `15-release-decision.json`, `human-release-decision.json` | **`READY_FOR_HUMAN_MERGE`** (`MODIFIED` resets review/release gates -> `FIX_PENDING`) |

### 2.2 Role Rotation Schedules (`CR-001`..`CR-006`)

Replace `Member A` / `Member B` (/ `Member C`) with real student names when invoking `--actor "<Name> (<Role>)"`:

- **2-Person Team (`Member A`, `Member B`)**:
  - `CR-001`: `PO/TL = Member A` | `HR/RM = Member B`
  - `CR-005`: `PO/TL = Member B` | `HR/RM = Member A`
  - `CR-002`: `PO = Member A`, `TL = Member B` | `HR = Member A`, `RM = Member B`
  - `CR-003`: `PO = Member B`, `TL = Member A` | `HR = Member B`, `RM = Member A`
  - `CR-004`: `PO/TL = Member A` | `HR/RM = Member B`
  - `CR-006` *(Live Defense)*: `PO/TL = Member B` | `HR/RM = Member A`
- **3-Person Team (`Member A`, `Member B`, `Member C`)**:
  - `CR-001`: `PO/TL = A` | `HR = B` | `RM = C`
  - `CR-005`: `PO = B`, `TL = C` | `HR = A` | `RM = B`
  - `CR-002`: `PO = C`, `TL = B` | `HR = C` | `RM = A`
  - `CR-003`: `PO = A`, `TL = C` | `HR = B` | `RM = A`
  - `CR-004`: `PO = B`, `TL = A` | `HR = C` | `RM = B`
  - `CR-006` *(Live Defense)*: `PO = C`, `TL = B` | `HR = A` | `RM = C`

---

## 3. Internal Antigravity Build Swarm Reference *(Development Crew Only)*

Used internally via `.agents/skills/define-team/SKILL.md` to engineer and audit this repository (`ADR-001` & `ADR-002`):

| Internal Worker | Model Pin | Development Role |
| :--- | :--- | :--- |
| `coordinator` | Session model | Orchestrated Phase 1–4 swarm turns and enforced human checkpoints. |
| `coder-carbon` | `gemini-4-carbon-high` | Built Slice B / Bucket B (`contracts.py`, `prompts.py`, `agents.py`, `workflows.py`, CLI scripts, `tests/eval/`, E2E tests). |
| `coder-hydrogen` | `gemini-4-hydrogen-xhigh` | Built Slice A / Bucket A (`secret_scanner.py`, `state.py`, `tools.py`, `verify_repo.py`, `.semgrep/`, CI, M0 lint fix). |
| `debate-arbiter` | Inherit | Moderated Carbon vs Hydrogen debates and authored `ADR-001` & `ADR-002`. |
| `reviewer-readability` | Inherit | Read-only Clean Code & ADK architecture auditor (`RF-*` / `RF-S3-*`). |
| `reviewer-edge-cases` | Inherit | Read-only FSM, boundary, and negative-test auditor (`EC-*` / `EC-S3-*`). |
| `reviewer-security` | Inherit | Read-only sandbox, symlink, prompt-injection, and SAST/SCA auditor (`SEC-*` / `SEC-S3-*`). |
| `guardian-context` | Inherit | Authored and synchronized `README.md`, `docs/*.md`, and `docs/context/*.md`. |
| `defense-author` | Inherit | Authored `PROJECT_EXPLAINED_AND_DEFENSE_GUIDE.md` for human team defense prep. |
