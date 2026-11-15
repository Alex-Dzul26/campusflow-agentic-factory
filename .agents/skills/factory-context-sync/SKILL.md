---
name: factory-context-sync
description: >-
  Maintains persistent project memory across sessions and milestones without
  violating Context Engineering rules (no full-repo dumps). Use at the start and
  end of every session, after Human Gate decisions, after Dual-Coder Debates, and
  after completing any milestone or Change Request run.
---

# Zero-Context-Loss Protocol (`factory-context-sync`)

Never rely on chat history to remember project state, human role assignments, architectural decisions, or milestone progress. Persist state in structured Markdown files under `docs/context/` and `docs/debates/`.

---

## 1. Context Hierarchy (Read Order on New Session)

To stay under Free Tier TPM quotas and respect the course's **Context Engineering** rubric (10 pts), load files selectively:

1. **`docs/context/CONTEXT_HUB.md`** *(Always read first — < 200 lines)*:
   - Single-page executive state: current milestone (`F0`–`F7`), active Change Request, baseline test/lint status, human role rotation state, and next immediate action.
2. **`docs/context/TEAM_ROSTER_AND_CONTRACTS.md`** *(Read when spawning agents or checking permissions)*:
   - Full contracts for both the Antigravity Build Swarm (`coder-carbon`, `coder-hydrogen`, reviewers) and the 7 runtime ADK Factory agents + 4 Human Roles.
3. **`docs/debates/ADR-*.md`** *(Read only relevant ADRs when modifying `factory_app/` or a CR)*:
   - Binding architectural decisions from Dual-Coder Debates so future agents do not relitigate settled designs.
4. **`docs/REPO_MAP.md` -> Targeted Source Files**:
   - Discover -> Select -> Read only affected files. **Never dump the entire repository into a prompt.**

---

## 2. Mandatory Update Triggers

Update `docs/context/CONTEXT_HUB.md` (and `docs/context/MILESTONE_TRACKER.md` when milestones advance) immediately after:
- Any Dual-Coder Debate completes (link the new `docs/debates/ADR-XXX-*.md`).
- Any Human Gate decision (`APPROVED`, `MODIFIED`, `REJECTED`, `DEFERRED`) is recorded.
- Deterministic verification baseline changes (e.g., tests count, `xfail` count, `ruff` status, `semgrep`/`pip-audit` status).
- Any Change Request run (`runs/CR-XXX/`) advances state or reaches `READY FOR HUMAN MERGE`.

---

## 3. Protected Files (NEVER Modify During Context Sync)

- `docs/REQUIREMENTS.md` — Immutable product requirements source of truth.
- `docs/SPEC.md` — Immutable baseline specification (unless explicitly authorized by a human gate outside implementation).
- `.env` — Secrets file (never read values into chat, never commit).
