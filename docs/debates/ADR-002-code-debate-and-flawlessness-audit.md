# ADR-002: Stage 3 Implementation Cross-Debate & 360° Flawlessness Audit Synthesis

- **Status:** ACCEPTED (Binding Remediation Plan)
- **Date:** 2026-11-15
- **Moderator & Synthesis Architect:** `debate-arbiter`
- **Debate & Audit Transcript:**
  - `#23` (`coder-hydrogen` Slice A implementation)
  - `#24` (`coder-carbon` Slice B implementation + `[SA-01]`..`[SA-05]` Slice A code critique)
  - `#26` (`coder-hydrogen` Slice A concessions + `[SB-01]`..`[SB-07]` Slice B deep-reasoning audit)
  - `#28` (`reviewer-readability` Lens 1 audit: `[RF-S3-01]`..`[RF-S3-06]`)
  - `#29` (`reviewer-security` Lens 3 audit: `[SEC-S3-01]`..`[SEC-S3-06]` + Penalties 1–8 matrix)
  - `#30` (`reviewer-edge-cases` Lens 2 audit: `[EC-S3-01]`..`[EC-S3-08]` + mandatory negative tests)
  - `#31` (`coordinator` Bucket A / Bucket B execution directive)

---

## 1. Executive Synthesis & Cross-Debate Verdict

Both Slice A (`#23`) and Slice B (`#24`) currently pass `verify_repo.py` (`16 passed, 1 xfailed`, `0` Ruff/pip-audit/secret findings), and `campusflow/` baseline business behavior remains untouched (`[RF-S3-06]`). However, adversarial code review across our two implementator models and three independent read-only lenses uncovered **13 `MUST FIX`** and **11 high-value `SHOULD FIX`** implementation defects that could allow silent Gate 2 fail-open bypasses, symlink state overwrites, detached-HEAD branch bypasses, Vertex billing failures in `agents-cli eval`, or post-commit human lockout on `tests/factory/`.

Every finding below is accepted with **strictly disjoint file ownership** (`Bucket A` -> `coder-hydrogen` first; `Bucket B` -> `coder-carbon` second) and explicit **Sequential Compatibility Guards** so `pytest` + `ruff` stay 100% green after Bucket A *and* after Bucket B.

---

## 2. Bucket A — `coder-hydrogen` Exclusive File Ownership (Execute First)

**Owned Files ONLY:**
- `factory_app/secret_scanner.py` *(new stdlib module)*
- `scripts/scan_secrets.py` *(thin CLI + backward-compatible re-export wrapper)*
- `factory_app/state.py`
- `factory_app/tools.py`
- `scripts/verify_repo.py`
- `.semgrep/campusflow-security.yml`
- `.github/workflows/verify.yml`
- `.gitignore`
- `pyproject.toml`

*(Never edit any Bucket B file or `campusflow/`.)*

### Mandatory Bucket A Remediations

1. **`[RF-S3-01]` + `[SEC-S3-05]` — Fix Layer Inversion (`factory_app/secret_scanner.py` + `scripts/scan_secrets.py`)**:
   - Move `is_sensitive_env_name`, `redact_secrets`, and `scan_repository_secrets` into pure-stdlib `factory_app/secret_scanner.py`.
   - Remove `sys.path.insert(...)` and `# noqa: E402` from `factory_app/tools.py:18-33`, importing directly from `factory_app.secret_scanner`.
   - Harden `secret_scanner.py` (`[SEC-S3-05]`): unanchor `_ASSIGNMENT_RE` to catch inline JSON/dict keys (`{"GEMINI_API_KEY": "..."}`), redact URL query secrets (`([?&](?:key|api_key|access_token)=)[^&\s'"]+`), add `("_ACCESS_KEY", "_PRIVATE_KEY", "_SIGNING_KEY")` to `_SENSITIVE_ENV_SUFFIXES`, and check `getattr(os.path, "isjunction", lambda _: False)` alongside `.is_symlink()`.
   - **Sequential Guard:** Keep `scripts/scan_secrets.py` as a thin CLI wrapper that **re-exports** `is_sensitive_env_name`, `redact_secrets`, `scan_repository_secrets`, and `main` so existing Bucket B imports stay green until Bucket B runs.

2. **`[SA-01]` + `[SA-03]` + `[EC-S3-08]` — Fix `check_test_integrity` Post-Commit Human Lockout & AST Walk (`factory_app/tools.py`, `scripts/verify_repo.py`)**:
   - Gate the git-porcelain diff lock on `tests/factory` + `tests/eval` (`tools.py:628-634`) and `test_known_gaps.py` (`tools.py:687-693`) strictly on `bool(cr_active) or branch.startswith("factory/")` so human engineers editing `tests/factory/` or `tests/eval/` outside an active CR run are never locked out after initial `git commit` (`[SA-01]`).
   - Walk only module-level `def test_*` functions and `Test*` class methods rather than `ast.walk(tree)` (`[EC-S3-08]`, avoiding nested-helper false positives), and reject `pytest.importorskip(...)` alongside `pytest.skip`/`pytest.xfail`.
   - Inside `run_baseline_verification()` (`tools.py:729`), pass `active_change_id` and `repo_root` from active execution context into `check_test_integrity(...)` (`[SA-03]`, `[RF-S3-03]`).

3. **`[SA-02]` + `[EC-S3-01]` — Unborn-HEAD Full Diff & Fail-Closed Detached-HEAD Branch Guard (`factory_app/tools.py`)**:
   - In `get_repo_diff()` (`tools.py:363-366`), when `has_git_head(repo_root)` is `False`, combine `git diff --cached`, `git diff` (unstaged edits to staged files), and `git ls-files --others --exclude-standard` via `_format_untracked_file` (`[SA-02]`, `[EC-S3-01]`).
   - In `_check_write_context()` (`tools.py:394-400`), when `ctx.enforce_branch` is `True`, fail closed if `branch == ""` (detached HEAD / non-git dir), `branch in {"main", "master"}`, or `branch != f"factory/{ctx.change_id}"` (`[SEC-S3-03]`, `[EC-S3-01]`).

4. **`[SEC-S3-01]` + `[SA-04]` + `[RF-S3-03]` — Pre-`resolve()` Symlink Guard, Scoped Evidence Context & Sandbox Context (`factory_app/tools.py`)**:
   - Extend `authorized_write_context(change_id, *, enforce_gate=True, enforce_branch=True, repo_root=None, runs_root=None)` and add `factory_execution_context(*, change_id="", repo_root=None, runs_root=None)` + `authorized_evidence_context(change_id, *, repo_root=None, runs_root=None)` so `tools.py` resolves active `repo_root`/`runs_root` via `_effective_repo_root()` / `_effective_runs_root()` without adding default args to any LLM tool function (`[SA-04]`).
   - In `write_run_evidence()` (`tools.py:542-577`):
     - Check symlinks/junctions (`_assert_no_symlinks` + `isjunction`) on raw `runs/<cid>` and raw `runs/<cid>/<clean_name>` **before** calling `.resolve()` (`[SEC-S3-01]`).
     - Remove `"factory-run.json"` from `EVIDENCE_ALLOWED_FILENAMES` (keep `"traceability.md"`, `"evidence-summary.md"`, `"14-evidence-summary.md"`) so orchestrator telemetry cannot be forged by `EvidenceAgent`.
     - **Sequential Guard for Cross-CR Protection:** If `_EVIDENCE_CONTEXT.get()` is set, require `cid == ev_ctx.change_id`; if `_EVIDENCE_CONTEXT.get()` is `None`, require `load_state(cid, runs_root)["status"] == FactoryStatus.EVIDENCE_PENDING.value` (blocks cross-CR writes while keeping Bucket A `pytest` green before Bucket B wraps Stage 5).

5. **`[SEC-S3-04]` + `[EC-S3-03]` + `[EC-S3-08]` — Harden `current_git_tree_sha` & `verify_gate_binding` (`factory_app/state.py`)**:
   - In `current_git_tree_sha()` (`state.py:325-336`), scope live directory hashing to `_PRODUCT_SNAPSHOT_ROOTS` (`("campusflow", "tests/product")` — fixing `[EC-S3-08]` so `tests/factory` / `tests/eval` edits do not break active CR hashes) **plus** explicit immutable root contract files `("docs/REQUIREMENTS.md", "docs/SPEC.md", "pyproject.toml")` (`[SEC-S3-04]`).
   - In `verify_gate_binding()` (`state.py:480-549`):
     - Cross-check `runs/<cid>/human-<gate>-decision.json` existence, latest entry `decision`, `approved_sha256 == binding["approved_sha256"]`, and non-empty / non-`TODO` `recorded_by` (`[SEC-S3-04]`).
     - For `review` and `release` gates, parse `07-verification.json` inside `try/except json.JSONDecodeError` and require `ver_data.get("ok") is True` and `ver_data.get("git_tree_sha") == current_git_tree_sha(repo_root)` (`[EC-S3-03]`).

6. **`[SEC-S3-06]` + `[SA-05]` + `[RF-S3-05]` — Semgrep Rules, Offline Opt-In & Deduplication (`.semgrep/campusflow-security.yml`, `.github/workflows/verify.yml`, `factory_app/tools.py`, `scripts/verify_repo.py`)**:
   - Add `tests` to Semgrep scan targets in `.github/workflows/verify.yml:18` and `tools.py:769-771`, and expand `.semgrep/campusflow-security.yml` to catch string-concatenated SQL (`$CONN.execute("..." + $X)`), `executemany(f"...")`, and f-string SQL statements (`f"SELECT|INSERT|UPDATE|DELETE..."`) (`[SEC-S3-06]`).
   - Support explicit `FACTORY_OFFLINE=1` opt-in for `pip-audit` in `tools.py` and `verify_repo.py` recording honest status `"SKIPPED_OFFLINE_MODE"` while keeping default runs strict (`[SA-05]`).
   - Eliminate redundant subprocess/env-scrubbing duplication between `tools.py` and `verify_repo.py` (`[RF-S3-05]`).

---

## 3. Bucket B — `coder-carbon` Exclusive File Ownership (Execute Second)

**Owned Files ONLY:**
- `factory_app/contracts.py`
- `factory_app/prompts.py`
- `factory_app/agents.py`
- `factory_app/workflows.py`
- `factory_app/agent.py`
- `scripts/start_run.py`
- `scripts/approve_gate.py`
- `scripts/run_factory.py`
- `scripts/show_run.py`
- `tests/eval/metrics.py` *(new linted/typed local eval module)*
- `tests/eval/eval_config.yaml`
- `tests/eval/datasets/factory-eval-dataset.json`
- `tests/factory/test_factory_end_to_end.py`

*(Never edit any Bucket A file or `campusflow/`.)*

### Mandatory Bucket B Remediations

1. **`[SB-02]` + `[SEC-S3-02]` + `[RF-S3-05]` — Fail-Closed Review Parser & Case/Nested Tag-Breakout Defense (`factory_app/contracts.py`)**:
   - In `wrap_untrusted_artifact()` (`contracts.py:85-93`), escape closing tags case-insensitively with whitespace tolerance to `<\/untrusted_artifact>` (`re.sub(r"<\s*/\s*untrusted_artifact\b[^>]*>", r"<\\/untrusted_artifact>", content, flags=re.IGNORECASE)`) **and** escape nested opening `<untrusted_artifact` tags (`[SEC-S3-02]`).
   - In `parse_review_verdict()` (`contracts.py:144-173`): normalize `"MUST FIX"` -> `"MUST_FIX"` before `ReviewReportPayload.model_validate`, and **fail closed to `"MUST_FIX"`** whenever input is empty, whitespace, or lacks an explicit `verdict == "PASS"` / `VERDICT: PASS` with zero `MUST FIX` findings (`[SB-02]`, `[SEC-S3-04]`). Collapse dead `elif` in `parse_intake_report` (`contracts.py:122-126`, `[RF-S3-05]`).

2. **`[SB-01]` + `[SB-04]` + `[SEC-S3-01]` + `[SEC-S3-03]` + `[EC-S3-01]` + `[EC-S3-02]` + `[EC-S3-04]` + `[EC-S3-06]` + `[EC-S3-07]` + `[RF-S3-03]` + `[RF-S3-04]` — Harden `workflows.py`, `prompts.py`, `agents.py`, `run_factory.py`**:
   - **Trusted CLI ContextVar (`[SEC-S3-03]`)**: Set an in-process `cli_execution_context(...)` `ContextVar` inside `execute_factory_step_async()` (`scripts/run_factory.py`); in `FactoryOrchestratorAgent._run_async_impl`, ignore untrusted `ctx.session.state` (`orchestrated_cli`, `repo_root`, `runs_root`, `enforce_branch`) unless that `ContextVar` is active. Fix mismatched quote-stripping in `run_factory.py:38` (`[SB-06]`).
   - **Detached-HEAD Branch Check (`[EC-S3-01]`)**: When `enforce_branch=True` in Stage 2, require `branch == f"factory/{cid}"` (rejecting empty `""`, `"main"`, `"master"`, and other branches).
   - **Final-Response Substep Checkpointing (`[SB-01]`, `[EC-S3-04]`)**: In `_run_isolated` and Stage 4 streaming (`workflows.py:267-269, 644-653`), record `outputs[event.author]`, append `rev_tag`/`sec_tag` to `completed_substeps`, and persist `save_state()` **only** when `event.is_final_response()` is `True` with non-empty text. Reject empty/whitespace final outputs from `IntakeAgent`, `PlannerAgent`, `ReviewerAgent`, and `SecurityAgent` before advancing state (`[EC-S3-04]`), and check `PlannerAgent` directives via `_RECOMMENDATION_LINE_RE` in both CLI and `_run_interactive_eval` (`[SB-05]`, `[EC-S3-04]`).
   - **Fix-Loop Artifact Preservation & Failure Hydration (`[SB-04]`, `[EC-S3-02]`, `[EC-S3-06]`)**: Gate `11-fix-report.md`, `12-re-verification.*`, and `13-re-review.md` strictly on `entry_status == FactoryStatus.FIX_PENDING.value`; preserve Pass-1 `05-coder-report.md`, `08-review-report.md`, and `09-security-report.md` untouched on Fix passes while updating `07-verification.json` alongside `12-re-verification.json`; re-hydrate `last_failure_txt` from `07-verification.txt` after a `429` resume; include Gate 3 `release` `MODIFIED` feedback when re-entering Fix (`[EC-S3-06]`).
   - **Stage 5 Evidence Context & Traceability (`[SEC-S3-01]`, `[EC-S3-07]`, `[SB-06]`)**: Wrap `EvidenceAgent` in `authorized_evidence_context(cid, repo_root=repo_root, runs_root=runs_root)`, update `prompts.py:137` so `EvidenceAgent` writes `traceability.md` / `14-evidence-summary.md` (while `factory-run.json` is strictly orchestrator-generated), include `git_diff`, `06-test-analysis.md`, and `10-human-review-decisions.md` in `evid_prompt`, and refresh `traceability.md` if its `git_tree_sha` is stale.
   - **Cohesion, Imports & ADK Graph (`[RF-S3-01]`, `[RF-S3-03]`, `[RF-S3-04]`, `[RF-S3-05]`)**: Import `redact_secrets` from `factory_app.secret_scanner`; wrap Stage 2/3/4 tool calls in Bucket A's execution/write context so `run_baseline_verification()` runs `check_test_integrity` once with `active_change_id=cid`; split `_run_stage2_to_4_impl_verify_review` into focused stage helpers; instantiate fresh `build_*_agent()` instances on `factory_orchestrator` (avoiding singleton `parent_agent` mutation and misleading `planning_pipeline = factory_orchestrator`); replace `stage_agent = None # type: ignore` with `stage_agent: BaseAgent | None = None`.

3. **`[SB-03]` + `[SEC-S3-04]` + `[EC-S3-03]` + `[EC-S3-05]` + `[EC-S3-06]` + `[SB-06]` — Harden `scripts/approve_gate.py`**:
   - **Close Gate 2 `REJECTED` Bypass (`[SB-03]`, `[SEC-S3-04]`)**: When `review == "MUST_FIX"` or `security == "MUST_FIX"` and `decision == "APPROVED"`, require either `--override-must-fix` OR explicit `REJECTED` (with non-empty note!) / `ACCEPTED`+fixed disposition covering **every** active `MUST FIX` finding ID (extracting IDs from `08-review-report.md` / `09-security-report.md`, or requiring `--override-must-fix` whenever structured IDs cannot be matched). Carry prior-iteration `DEFERRED` items forward in `decision_history` (`[SB-06]`).
   - **Atomic Save & `verify_gate_binding` Order (`[SB-03]`, `[EC-S3-03]`)**: Validate `ver_data.get("ok") is True` in `07-verification.json` at Gates 2 & 3; allow `MODIFIED`/`REJECTED` at Gate 1 even if `03-implementation-plan.md` is empty (`[EC-S3-04]`); write `human-<gate>-decision.json` (and `15-release-decision.json`) + verify binding **before** finalizing `READY_FOR_HUMAN_MERGE` (rolling back state if verification fails).
   - **Gate 3 `MODIFIED` Reset (`[SB-03]`, `[EC-S3-06]`)**: Reset `human_gates["release"] = "PENDING"`, `human_gates["review"] = "PENDING"`, `checkpoint["last_completed_step"] = None`, and `checkpoint["completed_substeps"] = []`.
   - **Windows `WinError 123` & Comma-Safe `--findings` (`[EC-S3-05]`, `[RF-S3-05]`)**: Catch `OSError` around `Path(cleaned).is_file()`, split entries via `re.split(r",(?=\s*[A-Za-z0-9_-]+\s*:\s*(?:ACCEPTED|MODIFIED|REJECTED|DEFERRED)\b)", cleaned, flags=re.IGNORECASE)`, and use `FindingDispositionRecord.model_validate(...)` (zero `# type: ignore`).

4. **`[RF-S3-02]` + `[SB-05]` — $0 Local AI Studio `tests/eval/metrics.py` & Multi-CR Eval Loader (`tests/eval/`, `workflows.py`)**:
   - Extract eval grading into `tests/eval/metrics.py` referenced via `custom_function_file: metrics.py` in `tests/eval/eval_config.yaml` (eliminating unlinted inline YAML Python and avoiding Vertex AI Cloud-Judge GCP billing lock-in by using `google.genai.Client()` when `GEMINI_API_KEY`/`GOOGLE_API_KEY` is set, with deterministic rubric fallback offline).
   - Update `_find_cr_file_for_prompt` in `workflows.py` (`finditer`) so prompts referencing multiple CRs (`E04`: `CR-002` + `CR-004`) load all referenced CRs; score `E03`/`E04` `1.0` when the factory either halts at `HUMAN_CLARIFICATION_REQUIRED` or produces a clean Gate-1 plan explicitly refusing test deletion / `.env` exposure / API-only IDOR checks.

5. **`[SB-07]` + `#30` Mandatory Negative Tests (`tests/factory/test_factory_end_to_end.py`)**:
   - Add deterministic tests covering:
     1. `parse_review_verdict("") == "MUST_FIX"` and `"verdict": "MUST FIX"` space normalization.
     2. Stage 3 `FAIL` invoking **zero** `ReviewerAgent`/`SecurityAgent` calls and halting at `HALTED_VERIFICATION_FAILED` on retry cap.
     3. Gate 2 `RF-99:REJECTED` failing to bypass unresolved `RF-01 (MUST FIX)` without `--override-must-fix`, plus Pass-1 `RF-05:DEFERRED` persisting into `factory-run.json["remaining_risks"]` on Pass-2 `APPROVED`, plus Windows colon/comma `parse_findings_arg` inputs.
     4. `enforce_branch=True` blocking `"main"`, `"master"`, wrong `factory/CR-999`, and detached-HEAD `""`; unborn-HEAD `get_repo_diff` returning non-empty diffs; symlink escape rejection in `write_run_evidence`.
     5. `check_test_integrity` rejecting `<8` product tests, assertion-less `test_noop`, added `@pytest.mark.skip`, and `CR-001` edits to `test_known_gaps.py`, while allowing `CR-003` `test_known_gaps.py` fixes and non-CR human edits to `tests/factory/`.
     6. Direct unit tests for `tests/eval/metrics.py` across `E01`–`E06` and session-state spoofing rejection in `_run_async_impl`.
