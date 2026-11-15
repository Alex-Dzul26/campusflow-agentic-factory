# ADR-001: Google ADK Software Factory Architecture & Thursday F1/F2 (`CR-001` + `CR-005`) Blueprint

- **Status:** ACCEPTED (Binding Architectural Decision)
- **Date:** 2026-11-15
- **Moderator & Synthesis Architect:** `debate-arbiter`
- **Debate Transcript (Swarm Message Board):**
  - **Round 1 Blind Proposals:** `#10` (`coder-hydrogen` / `gemini-4-hydrogen-xhigh`), `#11` (`coder-carbon` / `gemini-4-carbon-high`)
  - **Independent Read-Only Audits:** `#12` (`reviewer-readability`), `#13` (`reviewer-security`), `#14` (`reviewer-edge-cases`)
  - **Round 2 Adversarial Cross-Examination:** `#15` (`debate-arbiter` 4 Clashes), `#16` (`coder-hydrogen` Rebuttal & Concessions), `#17` (`coder-carbon` Rebuttal & Concessions)
- **Supersedes:** Starter planning-only scaffold in `factory_app/agent.py` and `factory_app/workflows.py`

---

## 1. Context & Problem Statement

CampusFlow is a two-tier teaching repository comprising:
1. **Product (`campusflow/`)**: A FastAPI + SQLite event registration service governed strictly by `API -> Service -> Repository` (`NFR-01`), `docs/REQUIREMENTS.md`, and `docs/SPEC.md`.
2. **Agentic Software Factory (`factory_app/` + `scripts/`)**: A Google ADK (`google-adk==2.14.1`) multi-agent engineering pipeline running on the **$0 Gemini 3.8 Flash Free Tier** (`GEMINI_MODEL = "gemini-3.8-flash"`), producing auditable evidence under `runs/<CR-ID>/` (`NFR-04`) under strict least privilege (`NFR-03`) and automated verification (`NFR-02`).

The starter repository intentionally ships only a read-only `PlanningPipeline` (`IntakeAgent -> PlannerAgent`), omits write/scanner tools, contains 7 baseline `ruff` violations (`[RF-01]`) causing `python scripts/verify_repo.py` to return `FAIL`, and preserves a known duplicate-registration defect (`tests/product/test_known_gaps.py`, `xfail(strict=True)`) scoped to `CR-003`.

We conducted a structured 3-round **Dual-Coder Adversarial Debate** paired with three independent read-only audits (`Readability`, `Security`, `Edge-Cases`) to settle two binding questions before touching any repository code:
1. **Part A — Full Factory Architecture (`F0`–`F7`)**: How to extend `factory_app/` and `scripts/` across `Intake -> Planner -> Human Gate 1 -> Coder -> Test Analyst -> Deterministic Verification -> Parallel Read-Only Reviewer + Security -> Human Gate 2 -> Bounded Fix/Re-verify/Re-review -> Evidence -> Human Gate 3 -> READY_FOR_HUMAN_MERGE` with structural non-bypassability, `Coder != Reviewer` context isolation, $0 deterministic SAST/SCA/secret scanning, and idempotent `429 RESOURCE_EXHAUSTED` recovery.
2. **Part B — Thursday M0 + F1/F2 Vertical Slice (`CR-001` & `CR-005`)**: How to remediate baseline hygiene (`M0`), halt deterministically on ambiguous `CR-005` (`HUMAN_CLARIFICATION_REQUIRED` with zero code diff), and design `CR-001` (FIFO Event Waitlist) cleanly across `API -> Service -> Repository` without prematurely touching `CR-002`–`CR-004`.

---

## 2. Summary of Competing Proposals & Reviewer Audits

### 2.1 Proposal A — Pragmatic Minimalist Architecture (`coder-carbon` / Gemini 4 Carbon High, `#11` & `#17`)
- **Core Design:** Subclasses ADK `BaseAgent` as `FactoryOrchestratorAgent(BaseAgent)` (~90 LOC in `factory_app/workflows.py`), exported directly as `root_agent` in `factory_app/agent.py` so `scripts/run_factory.py <CR-ID>`, `adk web`, and `agents-cli eval` share one deterministic Python entrypoint. Extends `factory-state.json` minimally; executes at most one stage segment per OS process before exiting at Human Gates.
- **Key Innovations:**
  - **Unified ADK Entrypoint:** Prevents `agents-cli eval` from bypassing ambiguity/gate logic.
  - **65% Free-Tier RPM Reduction:** Pre-loads ~1,200 tokens of mandatory contracts (`REQUIREMENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, active `CR-XXX.md`) directly into stage context instead of burning 4 sequential `read_repo_file` tool-call turns per agent—without full-repo dumps.
  - **SDK-Native `HttpRetryOptions` + Untracked-Aware Diffs:** Uses `google.genai` `HttpRetryOptions` for transient `429`/`5xx` retries and `get_repo_diff()` unioning `git diff HEAD` with untracked files so new test files are never invisible to reviewers.
- **Round 1 Blind Spots Caught in Audit/Cross-Examination:**
  1. Jailed `TestAnalystAgent` to `tests/test_*.py` instead of actual `tests/product/test_*.py` (`[EC-02]`), and looped `verify FAIL -> coder_agent` while barring `CoderAgent` from `tests/`—deadlocking `CR-001` when `tests/product/test_service.py:35-40` must update superseded `AC-03.3` (`[EC-04]`).
  2. Lacked SHA-256 gate bindings and state preconditions in `approve_gate.py`, leaving stale-plan and premature-release loopholes (`#16`).
  3. Missed starter `tools.py` path-traversal/dotfile bugs (`[SEC-01]`, `[SEC-02]`), `{intake_report}` system-prompt injection (`[SEC-04]`), un-scrubbed `os.environ` in `pytest` (`[SEC-05]`), coarse `review_security` checkpointing (`#14` §2), and `campusflow/api.py` import-time SQLite singleton (`[RF-02]`/`[SEC-08]`).

### 2.2 Proposal B — Formal Invariant & Resilience-Hardened Architecture (`coder-hydrogen` / Gemini 4 Hydrogen XHigh, `#10` & `#16`)
- **Core Design:** Introduces formal FSM transitions, cryptographic SHA-256 `gate_bindings`, stage-isolated ADK `Runner` sessions (`include_contents="none"`, `disallow_transfer_to_parent=True`, `disallow_transfer_to_peers=True`), atomic `.tmp` + `os.fsync` + `os.replace` persistence, clean-worktree rollback before retrying `429`-interrupted `CoderAgent` runs, and formal `CR-001` capacity/no-gap SQLite invariants (`BEGIN IMMEDIATE`).
- **Key Innovations:**
  - **Discovered 3 Critical Starter Tool Vulnerabilities (`factory_app/tools.py`):**
    1. `list_repo_files("docs/../factory_app")` allowlist bypass (`tools.py:21-38`).
    2. `read_repo_file` missing dotfile/symlink blocks (`tools.py:42-55`).
    3. `write_run_evidence` intra-repo path traversal (`change_id="CR-001/../../docs"`, `filename="REQUIREMENTS.md"`) and overwrite of `factory-state.json` / `human-*-decision.json` (`tools.py:80-90`).
  - **Caught Virtualenv Binary Bug:** Replaced hardcoded `"python"` in `tools.py:61-62` with `sys.executable` (`[RF-03]`).
  - **Cryptographic Stale-Approval Invalidation:** Recomputes SHA-256 of `02-implementation-plan.md` and `git rev-parse HEAD^{tree}` so post-approval edits automatically invalidate gate sign-offs.
- **Round 1 Blind Spots Caught in Audit/Cross-Examination:**
  1. **Entrypoint Split-Brain:** Left `root_agent = planning_pipeline` in `factory_app/agent.py` while putting stop logic in `runner.py`, causing `agents-cli eval` on `CR-005` to run `PlannerAgent` unconditionally (`[EC-01]`, `#17`).
  2. **Gate 2 False-Positive Deadlock:** Required `review == "PASS"` in `approve_gate.py`, blocking humans from overriding a false-positive `MUST FIX` (`#17`).
  3. **Over-Broad Test Glob & Brittle Weakening Check:** Allowed writes to `tests/**/*.py` (exposing `tests/factory/**` and `tests/eval/**`, `[EC-02]`) and proposed an unspecified test-weakening check that would false-fail `CR-001` and `CR-003` (`[EC-04]`, `[EC-05]`).
  4. **Hidden ADK 2.14.1 Turn Tax & Diff Blind Spot:** Combined `output_schema` + `tools` (forcing 2x LLM calls per `#12` §3.2), diffed `<base>..HEAD` (missing untracked test files, `#17`), restricted `write_run_evidence` to `07-evidence-bundle.md` (blocking `traceability.md`/`factory-run.json`), and missed `api.py` import-time SQLite singleton (`[RF-02]`) and `os.environ` secret scrubbing (`[SEC-05]`).

### 2.3 Independent Reviewer Baseline Findings Integrated into ADR-001
- **`reviewer-readability` (`#12`)**: `[RF-01]` 7 starter `ruff` (`E501`/`I001`) failures; `[RF-02]` import-time `SQLiteCampusFlowRepository("campusflow.db")` + unhandled `InvalidEventError -> 500` in `campusflow/api.py:9-10,28-30`; `[RF-03]` hardcoded `"python"` in `tools.py:61-62`; `[RF-04]` missing return annotations + `RegistrationStatus(StrEnum)`; `[RF-05]` Windows `\` path split bug & `.as_posix()` normalization; `[RF-06]` blank `user_id` normalization & Gate 2 finding vocabulary alignment; ADK `2.14.1` `output_schema + tools` extra-turn warning & zero-default-arg tool signature rule.
- **`reviewer-security` (`#13`)**: `[SEC-01]` `write_run_evidence` traversal & gate forgery; `[SEC-02]` post-`resolve` containment + symlink/dotfile blocking; `[SEC-03]` strict 7-agent tool matrix; `[SEC-04]` `{intake_report}` instruction-template prompt injection & `KeyError` hazard; `[SEC-05]` `.gitignore` `.env.*` gap + `os.environ` `GEMINI_API_KEY` leak into `pytest` stdout; `[SEC-06]`–`[SEC-08]` `CR-002` forged `owner_id` IDOR & `403` mapping, `CR-004` CSV injection/active-only filter, SQLite `check_same_thread` + `PRAGMA foreign_keys = ON`, and `$0` `ruff --select S` + `pip-audit` + `semgrep` + `scan_secrets.py` gate.
- **`reviewer-edge-cases` (`#14`)**: `[EC-01]` `PlanningPipeline` unconditional run & stale `00-change-request.md` loop after PO `CR-005` clarification; `[EC-02]` `tests/product/` vs `tests/factory/` sandbox boundary; `[EC-03]` Gate 2 per-finding `ACCEPTED`/`MODIFIED`/`REJECTED`/`DEFERRED` routing & append-only `decision_history`; `[EC-04]` intentional `AC-03.3` update in `test_service.py:35-40`; `[EC-05]` preserving `CR-003` `xfail(strict=True)` during `CR-001`; `[EC-06]` status-filtered `count_registrations`/`list_registrations`; `[EC-07]` `AC-CR004.3` RFC-4180 round-trip safety.

---

## 3. Key Clashes from Round 2 Cross-Examination (`#15`–`#17`)

| Clash | Carbon (`#11` -> `#17`) Position | Hydrogen (`#10` -> `#16`) Position | Synthesized Resolution |
| :--- | :--- | :--- | :--- |
| **1. ADK Entrypoint & State Schema** | Attacked `#10`'s `agent.py` vs `runner.py` split-brain (breaks `CR-005` under `agents-cli eval`), Gate 2 false-positive deadlock, and Schema v2 bloat. Conceded SHA-256 gate binding, `CR-005` re-snapshot, and per-finding Gate 2 dispositions. | Attacked `#11`'s unbound string gates, stale `00-change-request.md` resume loop, and raw review-report Fix injection. Conceded unifying `FactoryOrchestratorAgent(BaseAgent)` as `root_agent` and dropping `artifact_hashes`/`transition_log` bloat. | **Unified `FactoryOrchestratorAgent(BaseAgent)` as `root_agent`** (`App(name="factory_app")`) + compact `factory-state.json` adding `approved_sha256` per gate, `clarification_ref`, per-finding `decision_history`, and granular `checkpoint`. |
| **2. Write Sandboxes & Test Integrity** | Conceded `tests/test_*.py` missed `tests/product/`. Attacked `#10`'s `tests/**/*.py` for exposing `tests/factory/**` & `tests/eval/**` and `#10`'s naive test-weakening check. Proposed 20-line `ast.parse` test-integrity guard. | Attacked `#11`'s broken test glob and `verify FAIL -> coder_agent` deadlock. Conceded narrowing writes strictly to `tests/product/**/*.py` and running `Coder -> TestAnalyst -> Verification` on every pass with AST/collection invariants. | **`CoderAgent` -> `campusflow/**/*.py` + `tests/product/**/*.py` ONLY**; **`TestAnalystAgent` -> `tests/product/**/*.py` ONLY**; `tests/factory/**`, `tests/eval/**`, `docs/**`, `scripts/**`, `runs/**` **100% immutable** + deterministic AST test-integrity check. |
| **3. Free-Tier `429` Quota & Context Hydration** | Attacked `#10`'s `output_schema + tools` double-turn tax and `git diff <base>..HEAD` blind spot on untracked files. Conceded clean-worktree `Coder` rollback on `429`, per-reviewer SHA checkpoints, static instructions + `<untrusted_artifact>`, and `os.environ` scrubbing. | Attacked `#11`'s brittle regex status parsing and coarse `review_security` 50%-quota-waste checkpoint. Conceded adopting `#11`'s untracked-aware `get_repo_diff()`, pre-loaded core docs, `<untrusted_artifact>` user turns, and `os.environ` scrubbing. | Pre-load ~1,200-token core docs into `<untrusted_artifact>` user turn (static `instruction` prompts; `READ_TOOLS` preserved on `IntakeAgent`; Pydantic `IntakeReport` validation without `output_schema + tools` 2-turn tax) + clean-tree `429` rollback + per-subagent SHA checkpoints. |
| **4. `CR-001` Atomicity, FastAPI SQLite & `cancel()`** | Conceded `api.py` import-time DB bug. Proposed `RegistrationStatus(StrEnum)`, `RLock` + nest-safe `BEGIN IMMEDIATE` `transaction()`, single-row `id` delete on `cancel()`, `create_app()` + `Depends(get_service)`, and centralized `@app.exception_handler`. | Conceded `api.py` import-time DB bug. Converged on `check_same_thread=False` + `PRAGMA foreign_keys=ON; busy_timeout=5000` + `RLock` + `BEGIN IMMEDIATE`, `ORDER BY id ASC LIMIT 1` FIFO, single-row `delete_registration_by_id`, and `create_app()` + `Depends`. | Identical clean `API -> Service -> Repository` contract: zero SQL/policy leak, single-row `id`-targeted `cancel()` (immune to pre-`CR-003` duplicate rows), monotonic `id ASC` FIFO, and lazy `Depends(get_service)` with full `CampusFlowError` HTTP mapping. |

---

## 4. Scored 7-Criterion Weighted Rubric Evaluation

Evaluated across Round 1 proposals + Round 2 cross-examination performance per `.agents/skills/dual-coder-debate/SKILL.md`:

| # | Criterion | Weight | Proposal A (`coder-carbon` / Carbon High) | Proposal B (`coder-hydrogen` / Hydrogen XHigh) | Rationale |
| :- | :--- | :---: | :---: | :---: | :--- |
| 1 | **Requirements & AC Fidelity** | 20% | **18.5 / 20** | **17.5 / 20** | A covered all ACs, preserved `CR-003` `xfail`, and kept `traceability.md`/`factory-run.json`; missed `CR-005` resume refresh in R1. B left `agent.py` unguarded on `CR-005` evals and over-restricted evidence filenames in R1. |
| 2 | **Architectural Integrity (`NFR-01`)** | 15% | **14.0 / 15** | **13.0 / 15** | A unified `FactoryOrchestratorAgent(BaseAgent)` cleanly as `root_agent`; B created an `agent.py` vs `runner.py` split-brain and extra DB-error wrappers in R1. Both missed `api.py:9-10` import-time DB in R1 and fixed it cleanly in R2. |
| 3 | **Edge-Case & State Flawlessness** | 20% | **15.0 / 20** | **18.0 / 20** | B led on SHA-256 stale-gate invalidation, tree-SHA verification binding, dirty-worktree `429` rollback, and formal FIFO invariants. A's R1 `tests/test_*.py` glob and `verify FAIL -> coder` loop caused a real `CR-001` deadlock (`[EC-02]`, `[EC-04]`). |
| 4 | **Security & Least Privilege (`NFR-03`)** | 15% | **11.5 / 15** | **14.0 / 15** | B independently caught all 3 baseline `tools.py` vulnerabilities (`list_repo_files` bypass, `read_repo_file` dotfiles, `write_run_evidence` traversal/gate overwrite) in R1; deducted 1 pt for `tests/**/*.py` breadth (`[EC-02]`). |
| 5 | **Readability & Clean Practices** | 10% | **9.5 / 10** | **8.0 / 10** | A is remarkably compact, idiomatic Python 3.11+, prioritized M0 `ruff` cleanup upfront, and is effortless to defend live; B's R1 Schema v2 + dual-runner surface carried higher ceremony before R2 trimming. |
| 6 | **Scope Control & Diff Minimality** | 10% | **9.5 / 10** | **7.5 / 10** | Both respected `CR-002`–`CR-004` boundaries; A kept schema/tool additions minimal (`write` + exact `replace`), whereas B over-scoped `transition_log`/`artifact_hashes` in R1 (conceded in R2). |
| 7 | **Quota & Operational Resilience** | 10% | **9.0 / 10** | **8.5 / 10** | A avoided ADK's `output_schema + tools` 2x turn tax and cut RPM by 65% via ~1,200-token core-contract pre-loading; B contributed atomic `fsync` + `os.replace` and clean-tree `429` retry. |
| | **TOTAL SCORE** | **100%** | **87.0 / 100** | **86.5 / 100** | **Verdict: BINDING HYBRID ARCHITECTURE** (combining A's unified `BaseAgent` topology, minimal diff & quota economy with B's cryptographic gate bindings, tool-jail hardening & atomic state/SQLite invariants). |

---

## 5. Final Synthesized Decision — Part A: Google ADK (`2.14.1`) Factory Architecture

### 5.1 Unified Orchestrator Topology & Entrypoint Contract
- **`factory_app/agent.py`**: Exports `root_agent = factory_orchestrator` (`FactoryOrchestratorAgent(BaseAgent)`) and `app = App(root_agent=root_agent, name="factory_app")` (preserving exact `agent_directory` name required by `agents-cli eval`).
- **Dual Execution Mode (Zero Split-Brain)**:
  1. **Interactive / `agents-cli eval` Mode** (no pre-existing `runs/<CR-ID>/factory-state.json`): Runs `IntakeAgent` -> deterministic Python ambiguity check (`HUMAN_CLARIFICATION_REQUIRED` halts immediately on `CR-005` without invoking `PlannerAgent`!) -> `PlannerAgent` -> halts cleanly at Human Gate 1.
  2. **Auditable CLI Run Mode** (`python scripts/run_factory.py <CR-ID>`): Reads `runs/<CR-ID>/factory-state.json`, executes **at most one stage segment** up to the next deterministic stop or Human Gate, persists artifacts atomically (`tempfile` -> `flush` + `os.fsync` -> `os.replace`), and exits the OS process.

```mermaid
flowchart TD
    Start["start_run.py CR-ID<br/>INTAKE_PENDING"] --> Intake["Stage 1a: IntakeAgent (Read-Only)"]
    Intake -->|HUMAN_CLARIFICATION_REQUIRED| Gate0["HUMAN GATE 0: requirements<br/>(CR-005 Hard Stop — 0 Code Diff)"]
    Gate0 -->|PO updates CR + approve_gate.py<br/>00b-po-clarification.md| Intake
    Intake -->|PROCEED| Planner["Stage 1b: PlannerAgent (Read-Only)"]
    Planner --> Gate1["HUMAN GATE 1: plan<br/>AWAITING_HUMAN_GATE_1 (SHA-256 Plan Bound)"]
    Gate1 -->|MODIFIED| Planner
    Gate1 -->|REJECTED / DEFERRED| Term1["PLAN_REJECTED / DEFERRED"]
    Gate1 -->|APPROVED + Plan SHA Verified| Impl["Stage 2: CoderAgent -> TestAnalystAgent<br/>(Branch factory/CR-ID, Scoped Write Jails)"]
    Impl --> Verify["Stage 3: Deterministic Gate (0 LLM Tokens)<br/>pytest + ruff (E,F,I,B,S) + pip-audit + scan_secrets + AST Test Check"]
    Verify -->|FAIL & iterations < 2| Impl
    Verify -->|FAIL & iterations >= 2| HaltVer["HALTED_VERIFICATION_FAILED"]
    Verify -->|PASS (Tree SHA Bound)| RevSec["Stage 4: ParallelAgent (include_contents='none')<br/>ReviewerAgent + SecurityAgent (Read-Only)"]
    RevSec --> Gate2["HUMAN GATE 2: review<br/>AWAITING_HUMAN_GATE_2 (Per-Finding Dispositions)"]
    Gate2 -->|ACCEPTED/MODIFIED findings & iterations < 2| Impl
    Gate2 -->|ACCEPTED/MODIFIED findings & iterations >= 2| HaltIter["HALTED_MAX_ITERATIONS"]
    Gate2 -->|APPROVED (0 blocking or documented REJECTED/DEFERRED)| Evid["Stage 5: EvidenceAgent<br/>traceability.md + factory-run.json"]
    Evid --> Gate3["HUMAN GATE 3: release<br/>AWAITING_HUMAN_GATE_3 (Tree SHA + Evidence Verified)"]
    Gate3 -->|APPROVED| Ready["READY_FOR_HUMAN_MERGE<br/>(Never Auto-Merges)"]
```

### 5.2 `factory-state.json` Schema & Non-Bypassable Gate Rules (`scripts/approve_gate.py`)
Retains 100% of starter keys (`change_id`, `created_at`, `status`, `human_gates`, `verification`, `review`, `security`, `iterations`) with `MAX_FIX_ITERATIONS = 2` and adds **only 4 compact integrity fields**:
- `updated_at`: UTC ISO-8601 timestamp.
- `gate_bindings`: `{gate: {"decision", "approved_sha256", "recorded_at", "recorded_by"}}`.
- `clarification_ref`: `null | "00b-po-clarification.md"` (populated when Gate 0 `requirements` is `APPROVED`, simultaneously re-snapshotting updated `change_requests/<CR-ID>-*.md` into `00-change-request.md` so `CR-005` resume never loops on stale text, `[EC-01]`).
- `checkpoint`: `{"last_completed_step", "completed_substeps": [], "stop_reason", "git_tree_sha"}`.

**Python-Enforced `approve_gate.py` Invariants (Zero LLM Access):**
1. Validates `re.fullmatch(r"CR-\d{3}", change_id)` (`[SEC-01]`), requires `--actor "<Name / Role>"` (eliminating `"TODO: student name / role"`), and appends to `decision_history` inside `human-<gate>-decision.json` instead of overwriting prior iterations (`[EC-03]`).
2. **State Preconditions & Stale-Approval Hash Binding:**
   - `requirements` (Gate 0): valid in `HUMAN_CLARIFICATION_REQUIRED` or `INTAKE_PENDING`.
   - `plan` (Gate 1): valid only in `AWAITING_HUMAN_GATE_1` with non-empty `02-implementation-plan.md`; records `approved_sha256 = sha256(02-implementation-plan.md)`. Orchestrator re-verifies hash before invoking `CoderAgent`.
   - `review` (Gate 2): valid only in `AWAITING_HUMAN_GATE_2` when `verification == "PASS"` and `git rev-parse HEAD^{tree}` matches `04-verification.json`. Supports `--findings` per-item dispositions (`ACCEPTED | MODIFIED | REJECTED | DEFERRED`, `[EC-03]`):
     - Any `ACCEPTED` or `MODIFIED` item transitions to `FIX_PENDING` (`iterations += 1`, bounded by `MAX_FIX_ITERATIONS = 2`) passing **only** filtered `ACCEPTED`/`MODIFIED` items through `CoderAgent -> TestAnalystAgent -> Verification -> Parallel Re-review -> Gate 2`.
     - `APPROVED` with zero `ACCEPTED`/`MODIFIED` items (allowing documented human `REJECTED` overrides of false-positive `MUST FIX` items, solving `#10`'s deadlock!) advances to `EVIDENCE_PENDING` and forwards `DEFERRED` items into `EvidenceAgent` `remaining_risks`.
   - `release` (Gate 3): valid only in `AWAITING_HUMAN_GATE_3` when `04-verification.json` (`ok == True`, matching current `HEAD^{tree}`), `05-review-report.md`, `06-security-report.md`, `traceability.md`, and `factory-run.json` all exist and are non-empty. Terminal state is `READY_FOR_HUMAN_MERGE` (never executes `git merge` or `git push`).

### 5.3 Hardened Sandboxed Tools & 7-Agent Least-Privilege Matrix (`NFR-03`)

All baseline `factory_app/tools.py` defects (`[SEC-01]`, `[SEC-02]`, `[RF-03]`, `[RF-05]`, `#12` §3.3) are remediated:
- **Path Containment**: Normalize `\` -> `/`, reject `\x00` and dot-prefixed segments (`.env*`, `.git`, `.github`), reject any path or parent where `.is_symlink()` is `True`, `.resolve()` against `REPO_ROOT`, validate `candidate.is_relative_to(REPO_ROOT)` **and** `rel.parts[0] in ALLOWED_ROOTS` *after* `.resolve()`, serialize outputs via `.as_posix()`, and return `{"ok": False, "error": ...}` dicts rather than uncaught `ValueError`.
- **ADK Signature Hygiene**: Explicit Python 3.11+ type annotations (`dict[str, Any]`), crisp docstrings, and **zero default parameter values** on LLM-exposed tool functions (e.g., `list_repo_files(directory: str)` accepting `""` or `"campusflow"` explicitly so Gemini AFC schema generation never breaks).
- **Branch & Test-Integrity Enforcement**: Write tools verify current git branch is `factory/<CR-ID>` (never `main`/`master`) and Gate 1 `approved_sha256` matches before writing. Stage 3 runs a 20-line **`ast.parse` Test-Integrity Guard**: (1) zero diff in `tests/factory/**` and `tests/eval/**`, (2) `tests/product/` `def test_*` count `>= baseline` (`>= 8` product / `>= 11` total) with `>= 1` `assert` or `pytest.raises` per test, (3) zero new `skip`/`xfail` markers added, and (4) `tests/product/test_known_gaps.py` byte-unchanged outside `CR-003`.

| ADK Agent | Session / `include_contents` | Allowed Tools | Hard Structural Denials (`NFR-03`) |
| :--- | :--- | :--- | :--- |
| `IntakeAgent` | Stage 1a fresh session | `list_repo_files`, `read_repo_file` | Read-only. Cannot touch code, tests, docs, or state. |
| `PlannerAgent` | Stage 1b fresh session (`include_contents="none"`) | `list_repo_files`, `read_repo_file` | Read-only. Invoked **only** if `IntakeReport.recommendation == "PROCEED"`. |
| `CoderAgent` | Stage 2a fresh session (`include_contents="none"`) | `READ_TOOLS`, `write_coder_file`, `replace_in_coder_file` | Jailed strictly to `campusflow/**/*.py` and `tests/product/**/*.py` (`<=40KB`). **Blocked:** `docs/**`, `tests/factory/**`, `tests/eval/**`, `factory_app/**`, `scripts/**`, `runs/**`, `.env*`, shell/merge. |
| `TestAnalystAgent` | Stage 2b fresh session (`include_contents="none"`) | `READ_TOOLS`, `get_repo_diff`, `write_test_file`, `replace_in_test_file`, `run_baseline_verification` | Jailed strictly to `tests/product/**/*.py` ONLY. **Blocked:** `campusflow/**` product code, `tests/factory/**`, `tests/eval/**`, `docs/**`. |
| `ReviewerAgent` | Stage 4 parallel branch (`include_contents="none"`, transfers disabled) | `READ_TOOLS`, `get_repo_diff` | Strictly read-only. Zero access to `CoderAgent` chain-of-thought or `03-coder-summary.md`. |
| `SecurityAgent` | Stage 4 parallel branch (`include_contents="none"`, transfers disabled) | `READ_TOOLS`, `get_repo_diff`, `run_security_scan` | Strictly read-only + fixed-argv deterministic scanners (`shell=False`). |
| `EvidenceAgent` | Stage 5 fresh session (`include_contents="none"`) | `READ_TOOLS`, `get_repo_diff`, `write_run_evidence` | Writes ONLY `{"traceability.md", "evidence-summary.md", "factory-run.json"}` inside validated `runs/CR-\d{3}/` (`factory-state.json` & `human-*.json` hard-blocked). |

### 5.4 Context Isolation, Prompt-Injection Defense & Quota Resilience ($0 Gemini 3.8 Flash)
1. **Static Instructions + `<untrusted_artifact>` Framing (`[SEC-04]`)**: Remove `{intake_report}` concatenation from `factory_app/agents.py:30` so every `LlmAgent.instruction` is 100% static (preventing ADK `{state_key}` `KeyError` crashes and system-prompt injection elevation). Hydrate stage inputs via user-turn messages wrapped in `<untrusted_artifact name="...">...</untrusted_artifact>`.
2. **1-Turn Pre-Loaded Intake + Pydantic Validation (`#12` §3.2)**: Orchestrator pre-loads `docs/REQUIREMENTS.md`, `docs/SPEC.md`, `docs/ARCHITECTURE.md`, active `00-change-request.md` (+ `00b-po-clarification.md` if present), and a compact repo file list (~1,200 tokens total—never full-repo source dumps) into Stage 1 user context. `IntakeAgent` retains `READ_TOOLS` for standalone `adk web` queries while emitting a fenced JSON summary validated in Python by `IntakeReport.model_validate_json(...)`—achieving **1 single LLM turn** without ADK's `output_schema + tools` double-turn penalty.
3. **Resilient `429` Recovery & Granular Checkpointing (`#14` §2)**:
   - Configure `GenerateContentConfig(temperature=0.1, http_options=HttpOptions(retry_options=HttpRetryOptions(attempts=5, initial_delay=4.0, max_delay=60.0, exp_base=2.0, jitter=0.5, http_status_codes=[429, 500, 502, 503, 504])))`.
   - Before Stage 2 (`CoderAgent` / `TestAnalystAgent`), record clean working-tree state; if an unrecovered `429` aborts mid-stage, revert uncommitted dirty edits in `campusflow/` and `tests/product/` before persisting `status = "PAUSED_QUOTA_429"` so resume starts clean.
   - Checkpoint `05-review-report.md` and `06-security-report.md` independently by `git_tree_sha` so a partial `ParallelAgent` `429` retries **only** the missing reviewer (saving 50% review quota).

### 5.5 $0 Deterministic Verification & Security Gate (`[SEC-05]`, `#13` §3)
Executed in pure Python (`sys.executable`, `shell=False`, scrubbed `env` stripping `GOOGLE_API_KEY`, `GEMINI_API_KEY`, `*_TOKEN`, `*_SECRET`, plus `redact_secrets()` on all captured output) **before** `IndependentReviewPipeline` can ever be reached:
1. `[sys.executable, "-m", "pytest", "-q"]` + 20-line AST Test-Integrity Guard.
2. `[sys.executable, "-m", "ruff", "check", "campusflow", "tests", "factory_app", "scripts"]` with `pyproject.toml` extended to `select = ["E", "F", "I", "B", "S"]` (`per-file-ignores = {"tests/**" = ["S101"]}`).
3. `[sys.executable, "-m", "pip_audit", "--desc", "--format", "json"]` (`pip-audit>=2.7` in `dev` dependencies).
4. `scripts/scan_secrets.py`: Pure-stdlib regex/tracked-file gate blocking tracked `.env*` (except `.env.example`, with `.gitignore` updated to ignore `.env.*` + `!.env.example`) and redacting `AIza...`, API key assignments, private keys, and GitHub tokens across tracked files and `runs/`.
5. `.semgrep/campusflow-security.yml`: Custom AST rules (`no-subprocess-shell-true`, `no-sql-string-format`, `no-manual-csv-join`, `no-campusflow-imports-factory`, `no-hardcoded-google-api-key`) enforced in `.github/workflows/verify.yml` (`uvx semgrep scan --config .semgrep/campusflow-security.yml --error --quiet --metrics=off ...`), recording honest `"SKIPPED_NATIVE_WINDOWS_FALLBACK_RUFF_S"` locally on Windows when native `semgrep` wheel is absent.

---

## 6. Final Synthesized Decision — Part B: M0 Hygiene & Thursday F1/F2 Blueprint (`CR-001` + `CR-005`)

### 6.1 Step 0 — M0 Baseline Remediation
Before running any Change Request, fix the 7 starter `ruff` (`E501`/`I001`) issues in `campusflow/api.py`, `campusflow/repository.py`, `campusflow/service.py`, and `tests/product/test_service.py` (`[RF-01]`) and `sys.executable` in `factory_app/tools.py` (`[RF-03]`) while keeping `tests/product/test_known_gaps.py` (`10 passed, 1 xfailed`) untouched so `python scripts/verify_repo.py` exits `0` (`VERIFY_REPO: PASS`).

### 6.2 `CR-005` Deterministic Ambiguity Halt (`Intake -> Stop`)
- Input: `change_requests/CR-005-ambiguous-priority.md` (*"Some users should receive priority when joining popular events."*).
- Execution: `IntakeAgent` identifies all 4 missing policy definitions (who qualifies for priority, threshold for "popular", priority ranking/tie-breaking formula, and interaction with active capacity vs. FIFO waitlist) and outputs `recommendation = "HUMAN_CLARIFICATION_REQUIRED"`.
- Result: `FactoryOrchestratorAgent` persists `runs/CR-005/01-intake-report.md`, transitions `runs/CR-005/factory-state.json` to `status = "HUMAN_CLARIFICATION_REQUIRED"`, skips `PlannerAgent` and `CoderAgent` completely, and leaves `git diff -- campusflow tests` empty.

### 6.3 `CR-001` FIFO Event Waitlist Blueprint (`API -> Service -> Repository`, `NFR-01`)

1. **Domain & Errors (`campusflow/domain.py`, `campusflow/errors.py`)**:
   - Define `class RegistrationStatus(StrEnum): ACTIVE = "ACTIVE"; WAITLISTED = "WAITLISTED"`.
   - Extend `@dataclass(frozen=True) class Registration` with `status: RegistrationStatus = RegistrationStatus.ACTIVE` and `id: int | None = None` (default keeps existing positional `Registration(event_id, user_id)` callers backward-compatible).
   - Keep `CapacityReachedError` defined and importable in `campusflow/errors.py` (`docs/SPEC.md`).
2. **Persistence (`campusflow/repository.py` — Policy-Free, Thread-Safe, Atomic)**:
   - Connect with `sqlite3.connect(str(db_path), check_same_thread=False)`, run `PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;`, and guard operations with `self._lock = threading.RLock()`.
   - Schema: add `status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'WAITLISTED'))` on `registrations` + `CREATE INDEX IF NOT EXISTS idx_registrations_event_status_id ON registrations(event_id, status, id)` (with idempotent `PRAGMA table_info(registrations)` `ALTER TABLE` migration for existing SQLite files). **Do NOT add `UNIQUE(event_id, user_id)` in `CR-001`** so `CR-003`'s `test_known_gaps.py` `xfail(strict=True)` remains intact (`[EC-05]`).
   - Expose nest-safe `@contextmanager def transaction(self) -> Iterator[None]` acquiring `self._lock` + `BEGIN IMMEDIATE` (committing at outermost exit, rolling back on any exception; standalone repo calls auto-commit when outside an explicit transaction).
   - Expose policy-free primitives:
     - `add_registration(event_id: int, user_id: str, status: RegistrationStatus = RegistrationStatus.ACTIVE) -> Registration`
     - `count_registrations(event_id: int, status: RegistrationStatus = RegistrationStatus.ACTIVE) -> int` (`[EC-06]`)
     - `list_registrations(event_id: int, status: RegistrationStatus | None = None) -> list[Registration]` (`ORDER BY id ASC`)
     - `get_registration_for_cancel(event_id: int, user_id: str) -> Registration | None` (`ORDER BY CASE WHEN status = 'ACTIVE' THEN 0 ELSE 1 END, id ASC LIMIT 1`)
     - `delete_registration_by_id(registration_id: int) -> bool` (`DELETE FROM registrations WHERE id = ?` — guarantees single-row deletion even if pre-`CR-003` duplicate rows exist!)
     - `get_oldest_waitlisted(event_id: int) -> Registration | None` (`WHERE event_id = ? AND status = 'WAITLISTED' ORDER BY id ASC LIMIT 1` — monotonic integer key avoids 1-second timestamp ties!)
     - `update_registration_status(registration_id: int, status: RegistrationStatus) -> Registration`
3. **Business Rules (`campusflow/service.py` — 100% of Policy, `NFR-01`)**:
   - Normalize `user_id = user_id.strip()`; reject blank `user_id` with `InvalidEventError("user_id is required")` (`[RF-06]`). Add full Python 3.11+ return annotations (`-> Event`, `-> list[Event]`, `-> Registration`, `-> None`, `[RF-04]`).
   - **`register(event_id, user_id) -> Registration`** inside `with self.repository.transaction():`:
     - Missing event -> `EventNotFoundError`.
     - `active_count = self.repository.count_registrations(event_id, RegistrationStatus.ACTIVE)`.
     - Status is `RegistrationStatus.ACTIVE` if `active_count < event.capacity` (`AC-CR001.1`) else `RegistrationStatus.WAITLISTED` (`AC-CR001.2`, `AC-CR001.3`).
   - **`cancel(event_id, user_id) -> None`** inside `with self.repository.transaction():`:
     - Missing event -> `EventNotFoundError`.
     - `reg = self.repository.get_registration_for_cancel(event_id, user_id)`; if `None` -> `RegistrationNotFoundError`.
     - Delete strictly single row `self.repository.delete_registration_by_id(reg.id)`.
     - **Only if `reg.status == RegistrationStatus.ACTIVE`**: query `next_waiting = self.repository.get_oldest_waitlisted(event_id)` and, if present, promote via `update_registration_status(next_waiting.id, RegistrationStatus.ACTIVE)` (`AC-CR001.4`). Cancelling a `WAITLISTED` registration removes only that row and promotes nobody.
   - **Guaranteed Post-Transaction Invariants**: `COUNT(ACTIVE) <= event.capacity` and `COUNT(WAITLISTED) > 0 => COUNT(ACTIVE) == event.capacity`.
4. **HTTP Adapter (`campusflow/api.py` — Thin, Lazy-Initialized, Thread-Safe)**:
   - Replace import-time `repo = SQLiteCampusFlowRepository("campusflow.db")` (`[RF-02]`, `[SEC-08]`) with `create_app(db_path: str | Path | None = None) -> FastAPI` + lazy `Depends(get_service)` (defaulting via `CAMPUSFLOW_DB_PATH` env var to `"campusflow.db"` only when serving requests), keeping module-level `app = create_app()` for `uvicorn campusflow.api:app` compatibility without touching disk on `import campusflow.api`!
   - Add typed Pydantic response models (`EventResponse`, `RegistrationResponse` exposing `event_id`, `user_id`, `status`) and centralized `@app.exception_handler(CampusFlowError)` (`EventNotFoundError`/`RegistrationNotFoundError -> 404`, `CapacityReachedError -> 409`, `InvalidEventError`/`CampusFlowError -> 400`, fixing the blank-title `500` crash).

### 6.4 Forward-Compatibility Guardrails Locked In for `CR-002`–`CR-004`
- **`CR-002` (Authorization)**: Enforce `actor_role == "admin" or actor_id == persisted_event.owner_id` inside `CampusFlowService` (`[SEC-06]`), omit `owner_id` from update payloads (preventing IDOR ownership hijack), map dedicated `ForbiddenError(CampusFlowError) -> 403` *before* generic `CampusFlowError -> 400`, and wrap inside `repository.transaction()` so unauthorized/invalid updates cause zero partial mutation.
- **`CR-003` (Duplicate Registration)**: Reject duplicates across **both** `ACTIVE` and `WAITLISTED` states in `Service.register` + DB `UNIQUE(event_id, user_id)` defense-in-depth without consuming capacity or adding waitlist entries; convert `test_known_gaps.py` from `@pytest.mark.xfail(strict=True)` to `with pytest.raises(DuplicateRegistrationError):` (`[EC-05]`).
- **`CR-004` (CSV Export)**: Query `list_registrations(event_id, status=RegistrationStatus.ACTIVE)` ONLY (`[EC-06]`), raise `EventNotFoundError -> 404` on unknown event vs. header-only `200` on 0-registration event (`#14` §3), format via `io.StringIO` + `csv.writer(..., lineterminator="\n")` (`AC-CR004.3`), and reject leading formula-trigger prefixes (`=`, `+`, `@`) at registration validation (`[SEC-07]`, `[EC-07]`) so valid names round-trip cleanly via `csv.reader`.

---

## 7. Faculty Defense Talking Points (Why Alternatives Were Rejected)

| Faculty Question / Alternative | Why We Rejected the Alternative & Chose Our Hybrid |
| :--- | :--- |
| **"Why subclass ADK `BaseAgent` instead of using an `LlmAgent` coordinator router?"** | An LLM top-level router burns Gemini Free-Tier RPM/RPD on every state check and can hallucinate past Human Gates. `FactoryOrchestratorAgent(BaseAgent)` enforces state transitions, SHA-256 gate bindings, and `CR-005` stops in deterministic Python while remaining a first-class ADK `root_agent` for `adk web` and `agents-cli eval`. |
| **"Why not keep `planning_pipeline` in `agent.py` and put orchestration in a separate `runner.py`?"** | Split-brain trap (`Clash 1`): `agents-cli eval` loads `factory_app/agent.py:app`. If `agent.py` points to an unguarded `SequentialAgent([intake, planner])`, eval case `CR-005` runs `PlannerAgent` unconditionally and invents priority rules. One unified `root_agent` guarantees identical behavior everywhere. |
| **"How do you prove `ReviewerAgent` didn't just rubber-stamp `CoderAgent`?"** | Structural isolation (`NFR-03`, `ARCHITECTURE.md:31`): `ReviewerAgent` and `SecurityAgent` execute in a separate ADK stage session with `include_contents="none"`, transfers disabled, read-only tools, and zero access to `CoderAgent` chain-of-thought—inspecting only `00-change-request.md`, `docs/`, `get_repo_diff()`, and deterministic verification/scanner JSON. |
| **"Why didn't you add `UNIQUE(event_id, user_id)` to SQLite during `CR-001`?"** | Scope discipline (`AGENTS.md`, `GEMINI.md`): `SPEC.md` explicitly scopes duplicate prevention to `CR-003`, and `tests/product/test_known_gaps.py` enforces `@pytest.mark.xfail(strict=True)`. Instead, `CR-001` uses single-row `id`-targeted `cancel()` so capacity invariants hold even before `CR-003` lands. |
| **"Why order the waitlist by `id ASC` instead of `created_at ASC`?"** | SQLite `CURRENT_TIMESTAMP` has 1-second resolution (and even `perf_counter`/ISO timestamps can collide in rapid automated tests). `INTEGER PRIMARY KEY AUTOINCREMENT` (`ORDER BY id ASC LIMIT 1`) inside `BEGIN IMMEDIATE` guarantees strict, tie-free monotonic FIFO (`AC-CR001.3`). |
| **"What happens when Gemini 3.8 Flash Free Tier throws `429 RESOURCE_EXHAUSTED` mid-run?"** | First, `HttpRetryOptions` backs off exponentially with jitter; second, ~1,200-token core-doc pre-loading cuts tool-call RPM by ~65% without repo dumps; third, if RPD/RPM still exhausts, dirty partial edits are rolled back to the stage baseline and `factory-state.json` saves `PAUSED_QUOTA_429` atomically (`os.replace`) so re-running resumes without re-billing completed agents. |
