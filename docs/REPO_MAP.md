# Repository Map

| Path | Layer / System | Purpose |
| :--- | :--- | :--- |
| `AGENTS.md` | Governance | Repository operating contract, source-of-truth hierarchy, rules, and stop conditions |
| `GEMINI.md` | Governance | Coding guidance preserving product/factory boundaries and deliberate CR starter gaps |
| `PROJECT_MILESTONES.md` | Governance | Course milestone progression (`M0` Baseline through `M5` Evaluation & Final Defense) |
| `agents-cli-manifest.yaml` | Factory Config | Google Agents CLI manifest binding `agent_directory: factory_app` |
| `pyproject.toml` | Config | Python 3.11+ dependencies (`google-adk`, `fastapi`, `pydantic`, `pytest`, `ruff`, `pip-audit`) & lint rules |
| `.env.example` | Config | Safe template for `GOOGLE_API_KEY` (`$0` Google AI Studio Free Tier; `.env*` is gitignored) |
| `.semgrep/campusflow-security.yml` | Security Gate | Custom Semgrep SAST rules (shell safety, parameterized SQL, `csv.writer`, `NFR-01` imports, API keys) |
| `.github/workflows/verify.yml` | CI Gate | GitHub Actions pipeline running `scripts/verify_repo.py` and `semgrep scan` |
| `campusflow/domain.py` | Product (`Domain`) | Frozen `Event` and `Registration` product entities |
| `campusflow/errors.py` | Product (`Domain`) | `CampusFlowError` hierarchy (`InvalidEventError`, `EventNotFoundError`, `CapacityReachedError`, `RegistrationNotFoundError`) |
| `campusflow/repository.py` | Product (`Repository`) | Parameterized SQLite persistence (`SQLiteCampusFlowRepository`, zero business policy) |
| `campusflow/service.py` | Product (`Service`) | `CampusFlowService` business rules (`NFR-01`: `API -> Service -> Repository`) |
| `campusflow/api.py` | Product (`API`) | FastAPI HTTP adapter delegating to `CampusFlowService` |
| `factory_app/agent.py` | Factory (`ADK Root`) | Exports unified `root_agent = factory_orchestrator` and `app = App(..., name="factory_app")` |
| `factory_app/workflows.py` | Factory (`Orchestrator`) | `FactoryOrchestratorAgent(BaseAgent)` state machine, gate checks, `429` rollback, and stage runners |
| `factory_app/agents.py` | Factory (`Agents`) | 7 context-isolated `LlmAgent` builders (`Intake`, `Planner`, `Coder`, `TestAnalyst`, `Reviewer`, `Security`, `Evidence`) |
| `factory_app/prompts.py` | Factory (`Prompts`) | Static role instructions & `COMMON_RULES` for all 7 ADK agents |
| `factory_app/contracts.py` | Factory (`Schemas`) | Pydantic output/triage schemas, breakout-proof `<untrusted_artifact>`, and fail-closed parsers |
| `factory_app/state.py` | Factory (`State`) | `FactoryStatus` FSM, canonical §17 `ARTIFACTS`, atomic I/O, tree/artifact SHA-256 gate bindings, and worktree rollback |
| `factory_app/tools.py` | Factory (`Sandboxes`) | Least-privilege read/search/diff/write/evidence tools, AST `check_test_integrity`, and deterministic verification/scanner runners |
| `factory_app/secret_scanner.py` | Factory (`Security`) | Pure-stdlib credential & tracked-`.env*` scanner, symlink/junction detector, and subprocess env scrubber |
| `scripts/start_run.py` | CLI Helper | Initializes `runs/<CR-ID>/00-change-request.md` and `factory-state.json` (`INTAKE_PENDING`) |
| `scripts/run_factory.py` | CLI Helper | Executes the next bounded ADK factory stage segment for `CR-NNN` and prints `NEXT_ACTION` |
| `scripts/approve_gate.py` | CLI Helper | Records SHA-256-bound Human Gate decisions (`requirements`, `plan`, `review`, `release`) with `--actor` and `--findings` |
| `scripts/show_run.py` | CLI Helper | Prints redacted `factory-state.json` and `present_artifacts` for `CR-NNN` |
| `scripts/verify_repo.py` | CLI Helper | Standard deterministic repo gate (`pytest`, `ruff E,F,I,B,S`, `scan_secrets.py`, `pip-audit`, `check_test_integrity`) |
| `scripts/scan_secrets.py` | CLI Helper | Standalone CLI entrypoint for `factory_app.secret_scanner` |
| `change_requests/` | Work Input | `CR-001` (Waitlist), `CR-002` (Auth), `CR-003` (Duplicate Bug), `CR-004` (CSV Export), `CR-005` (Ambiguous Priority) |
| `docs/REQUIREMENTS.md` | Source of Truth | Immutable functional (`FR-01`..`FR-04`) and non-functional (`NFR-01`..`NFR-04`) product requirements |
| `docs/SPEC.md` | Source of Truth | Verifiable baseline CampusFlow behavioral specification |
| `docs/ARCHITECTURE.md` | Documentation | Product (`API -> Service -> Repository`) and Google ADK Factory architecture |
| `docs/AGENT_CONTRACTS.md` | Documentation | Formal contracts, permission matrix, and Human Gate rotation charter for the 7 ADK agents + 4 Human Roles |
| `docs/TASKS.md` | Documentation | Milestone task checklist (`T01`–`T12`) |
| `tests/product/` | Product Tests | `test_service.py` (baseline unit tests) and `test_known_gaps.py` (`CR-003` strict `xfail` marker) |
| `tests/factory/` | Factory Tests | `test_contracts.py` (repo invariants) and `test_factory_end_to_end.py` (FSM, gates, sandboxes, `429`, negative security tests) |
| `tests/eval/` | Agent Evals | `eval_config.yaml`, `metrics.py` (`$0` guardrail + optional AI Studio judge), and `datasets/factory-eval-dataset.json` (`E01`–`E06`) |
| `runs/` | Audit Evidence | Generated per-CR audit trail (`runs/CR-NNN/00-change-request.md` .. `15-release-decision.json`, `traceability.md`, `factory-run.json`) |
