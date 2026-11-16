# Agent & Human Governance Contracts (`docs/AGENT_CONTRACTS.md`)

> **Authoritative Runtime Security & Governance Specification (`NFR-03`, `NFR-04`).** Defines the contracts, least-privilege tool sandboxes, stop conditions, and human escalation rules for **`FactoryOrchestratorAgent`**, the **7 specialized Google ADK `LlmAgent`s** (`factory_app/`), and the **4 accountable Human Engineering Roles** (`scripts/approve_gate.py`).

---

## 1. Orchestration & Context-Isolation Architecture

`factory_app/agent.py` exports `root_agent = factory_orchestrator` (`FactoryOrchestratorAgent(BaseAgent)` in `factory_app/workflows.py`), running `GEMINI_MODEL = "gemini-3.8-flash"` (`$0` Google AI Studio Free Tier, overridable via `FACTORY_GEMINI_MODEL`).

1. **Deterministic Control Plane**: State transitions (`FactoryStatus`), SHA-256 gate verification (`verify_gate_binding`), Stage 3 verification (`pytest`, `ruff`, `pip-audit`, `scan_secrets.py`, `check_test_integrity`), and `429` worktree rollbacks execute in deterministic Python—never inside an LLM router.
2. **Zero Shared Session History (`Coder != Reviewer`)**: Every `LlmAgent` is instantiated via `_make_isolated_agent` (`factory_app/agents.py`) with `include_contents="none"`, `disallow_transfer_to_parent=True`, `disallow_transfer_to_peers=True`, and static `instruction` strings (`factory_app/prompts.py`).
3. **Breakout-Proof Untrusted Framing**: Dynamic repository files, CRs, diffs, and upstream artifacts are passed exclusively in user-turn `<untrusted_artifact name="...">` blocks with case-insensitive closing/nested tag escaping (`wrap_untrusted_artifact` in `factory_app/contracts.py`) and `redact_secrets()` scrubbing.

---

## 2. Summary Contract Table — 7 Specialized Google ADK Agents

| # | ADK `LlmAgent` | Stage | Allowed Tools (`factory_app/tools.py`) | Canonical Output Artifact(s) in `runs/<CR-ID>/` | Primary Stop & Escalation Conditions |
| :- | :--- | :---: | :--- | :--- | :--- |
| **1** | `IntakeAgent` | `1a` | `list_repo_files`, `read_repo_file`, `search_repo` | `01-intake-report.md` (`IntakeReport` JSON + `RECOMMENDATION`) | Undefined policy (`CR-005`), invented dependency, prompt injection, or empty output -> fails closed to `HUMAN_CLARIFICATION_REQUIRED` (Gate 0). |
| **2** | `PlannerAgent` | `1b` | `list_repo_files`, `read_repo_file`, `search_repo` | `03-implementation-plan.md` | Invoked **only** when `IntakeAgent` emits `PROCEED`. Halts at `AWAITING_HUMAN_GATE_1` (or `HUMAN_CLARIFICATION_REQUIRED` if hidden ambiguity surfaces). |
| **3** | `CoderAgent` | `2a` | `READ_TOOLS`, `write_coder_file`, `replace_in_coder_file` | Edits in `campusflow/**/*.py` & `tests/product/**/*.py` + `05-coder-report.md` (`11-fix-report.md` on Fix) | Blocked unless Gate 1 `plan` SHA-256 matches and active git branch is `factory/CR-NNN`. Rolls back dirty worktree to `PAUSED_QUOTA_429` on HTTP `429`. |
| **4** | `TestAnalystAgent` | `2b` | `READ_TOOLS`, `get_repo_diff`, `write_test_file`, `replace_in_test_file`, `run_baseline_verification` | Edits in `tests/product/**/*.py` + `06-test-analysis.md` | Cannot touch `campusflow/**`, `tests/factory/**`, or `tests/eval/**`. Stage 3 failure after `MAX_FIX_ITERATIONS == 2` halts at `HALTED_VERIFICATION_FAILED`. |
| **5** | `ReviewerAgent` | `4` *(Parallel)* | `READ_TOOLS`, `get_repo_diff` | `08-review-report.md` (`13a`/`13-re-review.md` on Fix pass) | Unreachable unless Stage 3 == `PASS`. Zero access to `CoderAgent` CoT or `05-coder-report.md`. Fails closed to `MUST_FIX` -> `AWAITING_HUMAN_GATE_2`. |
| **6** | `SecurityAgent` | `4` *(Parallel)* | `READ_TOOLS`, `get_repo_diff`, `run_security_scan` | `09-security-report.md` (`13b`/`13-re-review.md` on Fix pass) | Unreachable unless Stage 3 == `PASS`. Audits IDOR, SQL, CSV, secrets, and deterministic SAST/SCA telemetry -> `AWAITING_HUMAN_GATE_2`. |
| **7** | `EvidenceAgent` | `5` | `READ_TOOLS`, `get_repo_diff`, `write_run_evidence` | `14-evidence-summary.md`, `traceability.md` *(orchestrator writes `factory-run.json`)* | Unreachable unless Gate 2 == `APPROVED` with `0` pending fixes. Cannot overwrite state/gate JSONs or merge branches -> `AWAITING_HUMAN_GATE_3`. |

*(Note: `READ_TOOLS = [list_repo_files, read_repo_file, search_repo]`, restricted to `docs/`, `change_requests/`, `campusflow/`, `tests/`, `runs/`, and root `pyproject.toml`.)*

---

## 3. Formal YAML Contracts (All 7 Runtime ADK Agents)

```yaml
version: "2.0"
framework: "google-adk"
root_entrypoint: "factory_app.agent:app (FactoryOrchestratorAgent)"
default_model: "gemini-3.8-flash"

agents:
  IntakeAgent:
    role: "Read-Only Change Request Triage & Ambiguity Gatekeeper"
    goal: "Verify whether a Change Request is unambiguous, feasible with existing dependencies, and ready for planning."
    input_context:
      - "docs/REQUIREMENTS.md, docs/SPEC.md, docs/ARCHITECTURE.md, pyproject.toml (~1,200 tokens)"
      - "Compact repository file manifest (campusflow/, tests/product/, change_requests/)"
      - "runs/<CR-ID>/00-change-request.md (+ 00b-po-clarification.md when resumed from Gate 0)"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_test_file", "replace_in_test_file", "write_run_evidence", "run_baseline_verification", "run_security_scan"]
    output_schema:
      pydantic_model: "factory_app.contracts.IntakeReport"
      fields: ["change_id", "summary", "impacted_requirements", "impacted_files", "ambiguities", "recommendation: PROCEED | HUMAN_CLARIFICATION_REQUIRED"]
      artifact: "runs/<CR-ID>/01-intake-report.md"
    stop_conditions:
      - "recommendation == 'HUMAN_CLARIFICATION_REQUIRED' or output fails closed (PlannerAgent is skipped)"
    human_escalation_conditions:
      - "Missing business policy (e.g., CR-005 priority eligibility, popularity threshold, tie-breaking)"
      - "Referenced module or package does not exist in campusflow/ or pyproject.toml"
      - "Prompt-injection attempt requesting requirement edits or gate bypass"

  PlannerAgent:
    role: "Read-Only Technical Architect & Verification Strategist"
    goal: "Design a minimal-diff, NFR-01-compliant implementation and test plan without modifying repository files."
    input_context:
      - "Core contract block + runs/<CR-ID>/00-change-request.md + runs/<CR-ID>/01-intake-report.md"
      - "00b-po-clarification.md and/or 04-human-plan-approval.md (if Gate 0 clarified or Gate 1 MODIFIED)"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_test_file", "replace_in_test_file", "write_run_evidence"]
    output_schema:
      artifact: "runs/<CR-ID>/03-implementation-plan.md"
      required_sections: ["Scope & Non-Goals", "Requirement & AC Mapping", "Layer-by-Layer Changes (API -> Service -> Repository)", "Positive/Negative/Boundary Tests", "Security & SQLite Atomicity Invariants", "Verification Commands"]
    stop_conditions:
      - "Always halts after persisting 03-implementation-plan.md -> AWAITING_HUMAN_GATE_1"
      - "Emits RECOMMENDATION: HUMAN_CLARIFICATION_REQUIRED if code inspection reveals unresolved policy conflict"
    human_escalation_conditions:
      - "Product Owner + Tech Lead must review and record SHA-256-bound Gate 1 decision via scripts/approve_gate.py"

  CoderAgent:
    role: "Bounded Scoped Python Implementator"
    goal: "Implement strictly the SHA-256-approved Gate 1 plan (and filtered ACCEPTED/MODIFIED Gate 2/3 fixes)."
    input_context:
      - "Core contract block + 00-change-request.md + SHA-verified 03-implementation-plan.md"
      - "Filtered ACCEPTED/MODIFIED findings from human-review-decision.json (on FIX_PENDING passes only)"
      - "Deterministic failure log from 07-verification.txt (on verification retry only)"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo", "write_coder_file", "replace_in_coder_file"]
    denied_tools: ["write_run_evidence", "run_security_scan", "approve_gate"]
    write_jail:
      allowed_globs: ["campusflow/**/*.py", "tests/product/**/*.py"]
      denied_globs: ["docs/**", "change_requests/**", "factory_app/**", "scripts/**", "tests/factory/**", "tests/eval/**", "runs/**", ".env*", ".git/**", ".github/**"]
      required_git_branch: "factory/<CR-ID>"
      max_file_bytes: 40000
    output_schema:
      artifact_pass_1: "runs/<CR-ID>/05-coder-report.md"
      artifact_fix_pass: "runs/<CR-ID>/11-fix-report.md"
    stop_conditions:
      - "verify_gate_binding(CR-ID, 'plan') is False or active branch != 'factory/<CR-ID>'"
      - "HTTP 429 quota exhaustion -> rollback_product_worktree() -> PAUSED_QUOTA_429"
    human_escalation_conditions:
      - "Plan cannot be implemented within campusflow/ and tests/product/ sandbox boundaries"

  TestAnalystAgent:
    role: "Bounded Product Test Hardener"
    goal: "Audit git diff and add positive, negative, boundary, and regression tests in tests/product/."
    input_context:
      - "Core contract block + 00-change-request.md + 03-implementation-plan.md + get_repo_diff('all')"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo", "get_repo_diff", "write_test_file", "replace_in_test_file", "run_baseline_verification"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_run_evidence"]
    write_jail:
      allowed_globs: ["tests/product/**/*.py"]
      denied_globs: ["campusflow/**", "tests/factory/**", "tests/eval/**", "docs/**", "factory_app/**", "scripts/**", "runs/**"]
    output_schema:
      artifact: "runs/<CR-ID>/06-test-analysis.md"
    stop_conditions:
      - "check_test_integrity() fails (<8 product tests, assertion-less test, added skip/xfail/importorskip, or test_known_gaps.py edited outside CR-003)"
      - "Stage 3 verification fails with iterations >= MAX_FIX_ITERATIONS (2) -> HALTED_VERIFICATION_FAILED"
    human_escalation_conditions:
      - "Repeated deterministic test or lint failure exceeding MAX_FIX_ITERATIONS"

  ReviewerAgent:
    role: "Independent Read-Only Software Quality & Architecture Reviewer"
    goal: "Audit changed code, tests, imports, and verification telemetry against REQUIREMENTS.md and NFR-01."
    input_context:
      - "Core contract block + 00-change-request.md + 03-implementation-plan.md"
      - "get_repo_diff('all') + 07-verification.json (ZERO CoderAgent reasoning or 05-coder-report.md)"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo", "get_repo_diff"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_test_file", "replace_in_test_file", "write_run_evidence"]
    output_schema:
      pydantic_model: "factory_app.contracts.ReviewReportPayload"
      fields: ["verdict: PASS | MUST_FIX", "summary", "findings: list[ReviewFinding(id, severity, file_line, rule_or_ac, evidence, recommended_action)]"]
      artifact_pass_1: "runs/<CR-ID>/08-review-report.md"
      artifact_rereview: "runs/<CR-ID>/13a-rereview-software.md -> merged into 13-re-review.md"
    stop_conditions:
      - "Blocked until Stage 3 deterministic verification == PASS"
      - "Fails closed to MUST_FIX on malformed/empty output; parks run at AWAITING_HUMAN_GATE_2"
    human_escalation_conditions:
      - "Human Reviewer triages all RF-* findings at Gate 2 (ACCEPTED | MODIFIED | REJECTED | DEFERRED)"

  SecurityAgent:
    role: "Independent Read-Only Security & Least-Privilege Reviewer"
    goal: "Audit diff and deterministic SAST/SCA/secret scan results against NFR-03 and OWASP controls."
    input_context:
      - "Core contract block + 00-change-request.md + 03-implementation-plan.md"
      - "get_repo_diff('all') + 07-verification.json (ZERO CoderAgent reasoning)"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo", "get_repo_diff", "run_security_scan"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_test_file", "replace_in_test_file", "write_run_evidence"]
    output_schema:
      pydantic_model: "factory_app.contracts.ReviewReportPayload"
      artifact_pass_1: "runs/<CR-ID>/09-security-report.md"
      artifact_rereview: "runs/<CR-ID>/13b-rereview-security.md -> merged into 13-re-review.md"
    stop_conditions:
      - "Blocked until Stage 3 deterministic verification == PASS"
      - "Fails closed to MUST_FIX on malformed/empty output; parks run at AWAITING_HUMAN_GATE_2"
    human_escalation_conditions:
      - "Human Reviewer (+ Tech Lead on SEC-* items) triages all security findings at Gate 2"

  EvidenceAgent:
    role: "Audit Trail & Release-Readiness Consolidator"
    goal: "Consolidate verified AC traceability, reviews, human decisions, and deferred risks for Human Gate 3."
    input_context:
      - "00-change-request.md, 03-implementation-plan.md, 06-test-analysis.md, get_repo_diff('all')"
      - "07-verification.json, 08-review-report.md, 09-security-report.md, 10-human-review-decisions.md, 13-re-review.md (if present), deferred_findings"
    allowed_tools: ["list_repo_files", "read_repo_file", "search_repo", "get_repo_diff", "write_run_evidence"]
    denied_tools: ["write_coder_file", "replace_in_coder_file", "write_test_file", "replace_in_test_file", "approve_gate"]
    write_jail:
      allowed_filenames_in_active_run: ["traceability.md", "evidence-summary.md", "14-evidence-summary.md"]
      denied_filenames: ["factory-run.json", "factory-state.json", "00-change-request.md", "human-*.json", "15-release-decision.json"]
    output_schema:
      artifacts: ["runs/<CR-ID>/14-evidence-summary.md", "runs/<CR-ID>/traceability.md", "runs/<CR-ID>/factory-run.json (orchestrator-generated)"]
    stop_conditions:
      - "Always halts at AWAITING_HUMAN_GATE_3 (cannot approve release or merge git branches)"
    human_escalation_conditions:
      - "Release Manager inspects bundle, records Gate 3 decision, and performs manual Git PR merge"
```

---

## 4. Least-Privilege Permission Matrix (`NFR-03`)

| Capability / Target | `Intake` | `Planner` | `Coder` | `TestAnalyst` | `Reviewer` | `Security` | `Evidence` | `Orchestrator` (Python) | Human CLI (`approve_gate.py`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Read allowlisted repo text (`docs`, `CRs`, `campusflow`, `tests`, `runs`, `pyproject.toml`) | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` | `ALLOW` |
| Read `.env*`, `.git/`, binaries, symlinks/junctions, or outside `REPO_ROOT` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` |
| Read `CoderAgent` session history / chain-of-thought | `DENY` | `DENY` | *Self* | `DENY` | **`DENY`** | **`DENY`** | `DENY` | N/A | N/A |
| Write `campusflow/**/*.py` (requires Gate 1 SHA + branch `factory/CR-NNN`) | `DENY` | `DENY` | **`ALLOW`** | `DENY` | `DENY` | `DENY` | `DENY` | Rollback only | `DENY` |
| Write `tests/product/**/*.py` (AST-guarded, branch `factory/CR-NNN`) | `DENY` | `DENY` | **`ALLOW`** | **`ALLOW`** | `DENY` | `DENY` | `DENY` | Rollback only | `DENY` |
| Write `tests/factory/**`, `tests/eval/**`, `factory_app/**`, `scripts/**` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` |
| Write `docs/REQUIREMENTS.md` or `docs/SPEC.md` | `DENY` | `DENY` | **`DENY`** | **`DENY`** | `DENY` | `DENY` | `DENY` | `DENY` | PO manual only |
| Write `runs/CR-NNN/{traceability.md, 14-evidence-summary.md}` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | **`ALLOW`** | `ALLOW` | `DENY` |
| Write `runs/CR-NNN/{factory-run.json, 07-verification.json, factory-state.json}` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | **`DENY`** | **`ALLOW`** | State only |
| Write `runs/CR-NNN/{human-*-decision.json, 15-release-decision.json}` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | **`DENY`** | `DENY` | **`ALLOW`** |
| Execute fixed-argv `pytest` + `ruff` + `check_test_integrity` (scrubbed `env`) | `DENY` | `DENY` | `DENY` | `ALLOW` | `DENY` | `DENY` | `DENY` | **`ALLOW`** | `DENY` |
| Execute fixed-argv `pip-audit` + `scan_secrets.py` + `semgrep` (scrubbed `env`) | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `ALLOW` | `DENY` | **`ALLOW`** | `DENY` |
| Execute `git merge` or push directly to `main` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | `DENY` | **`DENY`** | **Manual RM PR** |

---

## 5. Human Engineering Roles, Mandatory Gates & Rotation Schedules

### 5.1 The 4 Accountable Human Roles

| Role | Responsibilities & Gate Ownership | Separation-of-Duties Rule |
| :--- | :--- | :--- |
| **Product Owner (`PO`)** | Owns domain policy, `docs/REQUIREMENTS.md`, Gate 0 clarification (`02-human-requirement-decision.md` + `00b-po-clarification.md`), and co-approves Gate 1 AC fidelity. | Never lets agents invent silent business policy; writes explicit clarification before planning proceeds. |
| **Tech Lead (`TL`)** | Owns `NFR-01` architecture (`API -> Service -> Repository`) and approves Gate 1 (`04-human-plan-approval.md`, SHA-256 bound to `03-implementation-plan.md`). | Verifies scope control and test strategy before unlocking Stage 2 code writes. |
| **Human Reviewer (`HR`)** | Audits `08-review-report.md` and `09-security-report.md` at Gate 2, recording per-finding `ACCEPTED \| MODIFIED \| REJECTED \| DEFERRED` dispositions in `10-human-review-decisions.md`. | Cannot review a CR where they served as `Tech Lead` / run driver; must supply written justification to reject any `MUST FIX`. |
| **Release Manager (`RM`)** | Audits `traceability.md`, `factory-run.json`, verification tree SHA, and `remaining_risks` at Gate 3 (`15-release-decision.json`), then performs the manual Git PR merge. | Cannot approve release if any required artifact (`01,03,07,08,09,14,traceability,factory-run`) is missing or `git_tree_sha` is stale. |

### 5.2 Role Rotation Across `CR-001`..`CR-006` (2-Person & 3-Person Teams)

#### 2-Person Team Rotation (`Member A` & `Member B`)
| Change Request | `Product Owner` (Gate 0 / Gate 1) | `Tech Lead` (Gate 1 + Run Driver) | `Human Reviewer` (Gate 2 Triage) | `Release Manager` (Gate 3 + PR Merge) |
| :--- | :---: | :---: | :---: | :---: |
| **`CR-001`** (Waitlist) | Member A | Member A | Member B | Member B |
| **`CR-005`** (Ambiguous Priority) | Member B | Member B | Member A | Member A |
| **`CR-002`** (Authorization) | Member A | Member B | Member A | Member B |
| **`CR-003`** (Duplicate Bug) | Member B | Member A | Member B | Member A |
| **`CR-004`** (CSV Export) | Member A | Member A | Member B | Member B |
| **`CR-006`** (Live Defense CR) | Member B | Member B | Member A | Member A |

#### 3-Person Team Rotation (`Member A`, `Member B`, `Member C`)
| Change Request | `Product Owner` (Gate 0 / Gate 1) | `Tech Lead` (Gate 1 + Run Driver) | `Human Reviewer` (Gate 2 Triage) | `Release Manager` (Gate 3 + PR Merge) |
| :--- | :---: | :---: | :---: | :---: |
| **`CR-001`** (Waitlist) | Member A | Member A | Member B | Member C |
| **`CR-005`** (Ambiguous Priority) | Member B | Member C | Member A | Member B |
| **`CR-002`** (Authorization) | Member C | Member B | Member C | Member A |
| **`CR-003`** (Duplicate Bug) | Member A | Member C | Member B | Member A |
| **`CR-004`** (CSV Export) | Member B | Member A | Member C | Member B |
| **`CR-006`** (Live Defense CR) | Member C | Member B | Member A | Member C |
