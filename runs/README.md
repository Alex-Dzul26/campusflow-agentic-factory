# Factory Run Evidence (`runs/<CR-ID>/`)

Every Change Request processed by the CampusFlow Agentic Software Factory produces a deterministic, SHA-256-bound evidence bundle under `runs/<CR-ID>/` (`NFR-04`, Course Spec §17):

```text
runs/CR-001/
  00-change-request.md               # Immutable Change Request snapshot
  00b-po-clarification.md            # Gate 0 Product Owner clarification (if CR was ambiguous)
  01-intake-report.md                # IntakeAgent triage & ambiguity report
  02-human-requirement-decision.md   # Gate 0 human decision summary (if triggered)
  03-implementation-plan.md          # PlannerAgent minimal-diff plan (SHA-256 bound at Gate 1)
  04-human-plan-approval.md          # Gate 1 Tech Lead / PO decision summary
  05-coder-report.md                 # CoderAgent scoped implementation report
  06-test-analysis.md                # TestAnalystAgent negative/boundary test report
  07-verification.txt                # Stage 3 deterministic pytest + ruff + security summary
  07-verification.json               # Stage 3 structured telemetry + git_tree_sha
  08-review-report.md                # Independent read-only ReviewerAgent report
  09-security-report.md              # Independent read-only SecurityAgent report
  10-human-review-decisions.md       # Gate 2 per-finding ACCEPTED/MODIFIED/REJECTED/DEFERRED log
  11-fix-report.md                   # Bounded Fix pass report (when Gate 2 triggers fixes)
  12-re-verification.txt             # Post-fix deterministic re-verification summary
  12-re-verification.json            # Post-fix structured telemetry + updated git_tree_sha
  13-re-review.md                    # Consolidated independent re-review & security report
  14-evidence-summary.md             # EvidenceAgent release-readiness synthesis
  traceability.md                    # AC -> Code -> Test -> Gate traceability matrix
  factory-run.json                   # Machine-readable audit record & remaining_risks
  15-release-decision.json           # Gate 3 Release Manager decision (READY_FOR_HUMAN_MERGE)
  factory-state.json                 # Atomic FSM state, gate_bindings, and 429 checkpoints
  human-<gate>-decision.json         # Append-only decision_history per gate
```

## Standard CLI Lifecycle

```bash
uv run python scripts/start_run.py CR-001
uv run python scripts/run_factory.py CR-001
uv run python scripts/approve_gate.py CR-001 plan APPROVED "AC-CR001.1..5 verified" --actor "Name (TL)"
uv run python scripts/run_factory.py CR-001
uv run python scripts/approve_gate.py CR-001 review APPROVED "Clean review" --actor "Name (HR)"
uv run python scripts/run_factory.py CR-001
uv run python scripts/approve_gate.py CR-001 release APPROVED "Ready for PR" --actor "Name (RM)"
uv run python scripts/show_run.py CR-001
```
