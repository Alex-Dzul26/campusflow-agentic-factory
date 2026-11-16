# Project Tasks (`T01`–`T12`)

- [x] **T01** Run baseline tests & remediate starter `ruff` hygiene (`scripts/verify_repo.py` -> `VERIFY_REPO: PASS`; `campusflow/` baseline preserved at `10` starter passes + `1` strict `xfail`, plus `9` end-to-end factory tests = `19 passed, 1 xfailed`).
- [ ] **T02** Configure local Google AI Studio API key in untracked `.env` (`GOOGLE_API_KEY`) and execute live Gemini Free-Tier runs (`CR-005` ambiguity stop + `CR-001`..`CR-004`).
- [x] **T03** Implement unified `IntakeAgent -> PlannerAgent` orchestration in Google ADK (`factory_app/agent.py`, `factory_app/workflows.py`, `scripts/run_factory.py`) with deterministic `CR-005` `HUMAN_CLARIFICATION_REQUIRED` halt.
- [ ] **T04** Execute live `CR-001` through ADK planning (`runs/CR-001/01-intake-report.md` + `03-implementation-plan.md`) using `.env` `GOOGLE_API_KEY`.
- [x] **T05** Implement SHA-256-bound Human Gate pause/resume across Gates 0, 1, 2, and 3 (`factory_app/state.py`, `scripts/approve_gate.py`, `scripts/show_run.py`).
- [x] **T06** Add bounded, branch-locked write sandboxes for `CoderAgent` (`campusflow/**/*.py`, `tests/product/**/*.py`) and `TestAnalystAgent` (`tests/product/**/*.py`) (`factory_app/tools.py`).
- [x] **T07** Wire deterministic verification (`pytest`, `ruff E,F,I,B,S`, `pip-audit`, `scripts/scan_secrets.py`, `.semgrep/campusflow-security.yml`, and AST `check_test_integrity` guard).
- [x] **T08** Wire context-isolated parallel read-only `ReviewerAgent` + `SecurityAgent` (`include_contents="none"`, `<untrusted_artifact>` framing, per-reviewer tree-SHA `429` checkpoints).
- [x] **T09** Implement Human Gate 2 per-finding triage (`ACCEPTED | MODIFIED | REJECTED | DEFERRED`), append-only `decision_history`, `MUST FIX` bypass protection, and `DEFERRED` risk carry-forward.
- [x] **T10** Implement bounded `Fix -> Re-verify (12-*) -> Re-review (13-*)` loop (`MAX_FIX_ITERATIONS = 2`) preserving Pass-1 audit artifacts.
- [x] **T11** Generate `14-evidence-summary.md`, `traceability.md`, and orchestrator-verified `factory-run.json` + Human Gate 3 `READY_FOR_HUMAN_MERGE` transition (`15-release-decision.json`).
- [x] **T12** Create 6 agent evaluation cases (`E01`–`E06`) in `tests/eval/datasets/factory-eval-dataset.json` + `$0` guardrail/judge evaluator in `tests/eval/metrics.py`.
