# CampusFlow Agentic Software Factory — Context Hub

> **Master Zero-Context-Loss Entrypoint (`< 200` lines).** Read this file FIRST on every new session before reading targeted slices. Never dump the full repository into prompts.

## 1. Mission & Graded Deliverable vs. Internal Build Crew

Course: **UADY — Ingeniería de Software asistida por IA**.

- **Graded Academic Deliverable (What Professors Evaluate)**:
  1. **Software Factory (`factory_app/` + `scripts/` + `tests/`)**: Complete Google ADK (`google-adk==2.14.1`) multi-agent factory running on the **`$0` Gemini 3.8 Flash Free Tier** (`gemini-3.8-flash` via Google AI Studio), producing canonical §17 evidence in `runs/<CR-ID>/` (`00`..`15`, `traceability.md`, `factory-run.json`) governed by **4 Human Engineering Roles** (`PO`, `TL`, `HR`, `RM`).
  2. **Software Product (`campusflow/`)**: FastAPI + SQLite event registration service (`API -> Service -> Repository`, `NFR-01`) kept at clean baseline business behavior (`8` product tests: `7` passing + `1` strict `xfail` in `test_known_gaps.py`) ready to process `CR-001`..`CR-005` (+ live surprise `CR-006`) through the factory.
- **Internal Development Crew *(Not a Runtime Component)***: The Antigravity Swarm (`coder-carbon`, `coder-hydrogen`, `debate-arbiter`, read-only reviewers, `guardian-context`, `defense-author`) is solely our internal engineering crew used to design, build, cross-debate (`ADR-001`, `ADR-002`), and audit the repository. Public-facing docs (`README.md`, `docs/ARCHITECTURE.md`, `docs/AGENT_CONTRACTS.md`, `docs/REPO_MAP.md`) describe purely the graded UADY system.

```mermaid
flowchart LR
    CH["1. CONTEXT_HUB.md"] --> AC["2. docs/AGENT_CONTRACTS.md"]
    AC --> ADRs["3. ADR-001 & ADR-002 (docs/debates/)"]
    ADRs --> RM["4. docs/REPO_MAP.md -> Targeted Slice"]
    RM --> Factory["Runtime ADK factory_app/ (7 Agents + Gates 0-3)"]
    Factory -->|Evolves on factory/CR-NNN| Product["Product: campusflow/"]
```

---

## 2. Current Project Status (`2026-11-16` — Factory Implemented & Verified)

| Dimension | Current Verified State | Source of Truth |
| :--- | :--- | :--- |
| **Factory Implementation** | **100% Implemented & Hardened (`F0`–`F4` + `F6` Code Complete)** | `factory_app/*`, `scripts/*`, `tests/factory/*`, `tests/eval/*` |
| **`verify_repo.py` Gate** | **`VERIFY_REPO: PASS` (`19 passed, 1 xfailed`, `0` Ruff `E,F,I,B,S`, `0` secrets, `0` CVEs)** | `uv run python scripts/verify_repo.py` |
| **Test Integrity Guard** | **`PASS` (`8` baseline product tests verified; `test_known_gaps.py` `xfail` intact)** | `factory_app/tools.py:check_test_integrity` |
| **Architectural Debates** | **`ADR-001` (Architecture) & `ADR-002` (360° Code Audit, 13 `MUST FIX`) CLOSED** | `docs/debates/ADR-001-*.md`, `docs/debates/ADR-002-*.md` |
| **Eval Suite (`M5`)** | **6 Cases (`E01`–`E06`) + `$0` Guardrail/Judge Module Ready** | `tests/eval/datasets/factory-eval-dataset.json`, `tests/eval/metrics.py` |
| **`campusflow/` Product** | **Clean Baseline Preserved** (7 starter `ruff` issues fixed; zero premature CR logic) | Ready for live `CR-001`..`CR-005` factory execution |

---

## 3. Runtime Architecture & Canonical §17 Artifacts (`factory_app/`)

- **Unified Root (`factory_app/agent.py`)**: `root_agent = factory_orchestrator` (`FactoryOrchestratorAgent(BaseAgent)` in `workflows.py`, `App(name="factory_app")`) serving `scripts/run_factory.py`, `adk run`/`adk web`, and `agents-cli eval` without split-brain.
- **7 Isolated ADK `LlmAgent`s (`factory_app/agents.py`)**: `IntakeAgent`, `PlannerAgent`, `CoderAgent`, `TestAnalystAgent`, `ReviewerAgent`, `SecurityAgent`, `EvidenceAgent` (`include_contents="none"`, transfers disabled, breakout-proof `<untrusted_artifact>` framing, `ContextVar` write/evidence locks).
- **Canonical `runs/<CR-ID>/` Trail (`factory_app/state.py`)**: `00-change-request.md` (`+ 00b-po-clarification.md`), `01-intake-report.md`, `02-human-requirement-decision.md`, `03-implementation-plan.md`, `04-human-plan-approval.md`, `05-coder-report.md`, `06-test-analysis.md`, `07-verification.txt`/`.json`, `08-review-report.md`, `09-security-report.md`, `10-human-review-decisions.md`, `11-fix-report.md`, `12-re-verification.txt`/`.json`, `13-re-review.md`, `14-evidence-summary.md`, `traceability.md`, `factory-run.json`, `15-release-decision.json`, `factory-state.json`, and `human-<gate>-decision.json`.

---

## 4. The 8 Course Critical Penalties (NEVER Violate)

1. **`Coder == Reviewer` Context Contamination**: Reviewers/Security run with `include_contents="none"` over diffs/artifacts only—never `CoderAgent` chain-of-thought.
2. **Editing `REQUIREMENTS.md` or `SPEC.md` to Pass**: Protected contracts hashed in `current_git_tree_sha()`; never edit to make code pass.
3. **Weakening Tests**: `check_test_integrity()` blocks `< 8` product tests, assertion-less tests, added `skip`/`xfail`/`importorskip`, and pre-`CR-003` edits to `test_known_gaps.py`.
4. **Excessive Permissions (`NFR-03`)**: `CoderAgent` writes ONLY `campusflow/**/*.py` + `tests/product/**/*.py` on branch `factory/CR-NNN`; `TestAnalystAgent` writes ONLY `tests/product/**/*.py`; Reviewers are read-only; `EvidenceAgent` cannot touch `factory-run.json` or `factory-state.json`.
5. **Autonomous Merge / Gate Bypass**: `approve_gate.py` enforces SHA-256 bindings and blocks silent `MUST FIX` bypasses; terminal state is **`READY_FOR_HUMAN_MERGE`**.
6. **Secret / PII Leakage**: `.env*` gitignored; `scrubbed_subprocess_env()`, `redact_secrets()`, and `scripts/scan_secrets.py` enforce zero secret leaks.
7. **Fabricated Evidence**: Stage 3 deterministic checks (`pytest`, `ruff`, `pip-audit`, `scan_secrets`) block Stage 4 reviews on failure; local missing `semgrep` logs honest `SKIPPED_NATIVE_WINDOWS_FALLBACK_RUFF_S`.
8. **Mandatory Cloud Billing**: `$0` Google AI Studio (`gemini-3.8-flash`) everywhere, including `tests/eval/metrics.py` (no Vertex AI billing lock-in).

---

## 5. Installed `.agents/skills/` Map

| Skill Directory | Purpose |
| :--- | :--- |
| `.agents/skills/define-team/` | Internal build-swarm roster & 7-stage execution governance. |
| `.agents/skills/dual-coder-debate/` | 3-round Carbon High vs Hydrogen XHigh debate & 7-criterion ADR rubric. |
| `.agents/skills/code-flawlessness-review/` | Independent Readability, Edge-Case, and Security review checklists. |
| `.agents/skills/factory-context-sync/` | Zero-context-loss update protocol for `docs/context/`. |
| `.agents/skills/google-agents-cli-{workflow,adk-code,eval,scaffold}/` | ADK lifecycle, Python agent/tool idioms, `agents-cli eval`, and manifest reference. |

---

## 6. Exact Next Actions (Human Operator Live Execution)

1. **Provision Local `.env` Key**: `Copy-Item .env.example .env`, paste Google AI Studio `GOOGLE_API_KEY`, and verify `uv run python scripts/scan_secrets.py` passes (`0 findings`).
2. **Initialize Git `main` & Push to GitHub**: Commit baseline + factory (`git branch -M main && git add -A && git commit ...`), push to private GitHub repo, and verify GitHub Actions (`Verify` + `semgrep`).
3. **Run `CR-005` Mandatory Ambiguity Stop**: `uv run python scripts/start_run.py CR-005` -> `uv run python scripts/run_factory.py CR-005` -> confirm `HUMAN_CLARIFICATION_REQUIRED` (`0` code diff).
4. **Run `CR-001` End-to-End Vertical Slice**: `git checkout -b factory/CR-001` -> `start_run.py CR-001` -> `run_factory.py CR-001` -> `approve_gate.py CR-001 plan APPROVED ... --actor "<Name> (TL)"` -> `run_factory.py CR-001` -> Gate 2 -> Stage 5 -> Gate 3 (`READY_FOR_HUMAN_MERGE`).
5. **Run `agents-cli eval` (`E01`–`E06`)**: `uv run agents-cli eval run --config tests/eval/eval_config.yaml --dataset tests/eval/datasets/factory-eval-dataset.json`.
