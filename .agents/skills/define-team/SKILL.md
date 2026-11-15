---
name: define-team
description: >-
  Defines, spawns, and orchestrates the specialized Human + AI Engineering Team
  for the CampusFlow Agentic Software Factory project. Use when starting a new
  milestone, Change Request, architectural design, or implementation cycle requiring
  dual implementators (Gemini 4 Carbon High + Gemini 4 Hydrogen XHigh), adversarial
  implementation debate, independent read-only code/edge-case/security reviews,
  deterministic verification gates, and zero-context-loss documentation.
---

# `/define-team` — Agentic Software Factory Engineering Team

This skill instantiates and governs our **Two-Tier Engineering Organization**:
1. **Tier 1 — Antigravity Meta-Swarm (Build & Debate Team)**: Multi-model AI specialists (`gemini-4-carbon-high`, `gemini-4-hydrogen-xhigh`, and independent verifiers) that design, debate, implement, and audit both `factory_app/` and `campusflow/`.
2. **Tier 2 — Runtime ADK Factory (`factory_app/`) + Human Engineering Roles**: The $0 Google-First reference stack (`google-adk` + `gemini-3.8-flash` via Google AI Studio + 4 mandatory Human Roles) evaluated during course grading and live defense.

---

## 1. Mandatory Pre-Flight Context Load (No Repo Dump)

Before spawning workers or proposing changes, read ONLY the targeted context slice:
1. `docs/context/CONTEXT_HUB.md` (current milestone, active state, non-negotiable rules)
2. `AGENTS.md` and `docs/ARCHITECTURE.md`
3. `docs/REQUIREMENTS.md` and `docs/SPEC.md` (**READ-ONLY SOURCE OF TRUTH — NEVER EDIT TO MAKE CODE PASS**)
4. Active `change_requests/CR-XXX-*.md` (if working on a specific CR)

---

## 2. Antigravity Meta-Swarm Roster & Model Pinning

When launching the Swarm via the `swarm` tool, use these exact lowercase roster names, model pins, workspace modes, and least-privilege boundaries:

| Roster Name | Pinned Model | Workspace | Role & Core Responsibility | Hard Boundaries |
| :--- | :--- | :--- | :--- | :--- |
| `coordinator` | *(Session model)* | `inherit` | **Swarm Captain & Gate Keeper**: Scopes tasks, triggers debates, enforces Human Gates, updates `docs/context/`. | Never writes product code inline; never auto-merges. |
| `guardian-context` | *(Inherit)* | `inherit` | **Requirements & Ambiguity Guardian**: Validates CR against `REQUIREMENTS.md`/`SPEC.md`, flags ambiguity (`HUMAN_CLARIFICATION_REQUIRED`), curates minimal file slices. | Strictly Read-Only. |
| `coder-carbon` | `gemini-4-carbon-high` | `share` | **Implementator Alpha (Pragmatic Clean Architect)**: Proposes & builds minimal-diff, high-cohesion, strict `API -> Service -> Repository` solutions with clean Python 3.11+ idioms. | Cannot self-approve; cannot touch `REQUIREMENTS.md`/`SPEC.md`; cannot weaken tests. |
| `coder-hydrogen` | `gemini-4-hydrogen-xhigh` | `share` | **Implementator Beta (Deep-Reasoning & Resilience Engineer)**: Proposes & builds failure-hardened solutions focusing on SQLite atomicity, concurrency, 429 backoff/checkpointing, and boundary safety. | Cannot self-approve; cannot touch `REQUIREMENTS.md`/`SPEC.md`; cannot weaken tests. |
| `debate-arbiter` | *(Inherit)* | `inherit` | **Implementation Debate Moderator & Synthesizer**: Cross-examines `coder-carbon` vs. `coder-hydrogen`, scores proposals on the 7-criterion rubric, and writes binding ADRs in `docs/debates/`. | Read-only over `campusflow/` and `factory_app/`; writes only `docs/debates/ADR-*.md`. |
| `reviewer-readability` | *(Inherit)* | `inherit` | **Readability & Best Coding Practices Reviewer**: Audits naming clarity, function size, type hints, Pydantic schemas, SOLID, DRY, `ruff` compliance, and hexagonal layer purity. | Strictly Read-Only. Zero shared reasoning context with coders. |
| `reviewer-edge-cases` | *(Inherit)* | `inherit` | **Edge-Case, Flawlessness & Test Analyst**: Hunts off-by-one bugs, FIFO ordering issues, null/unicode/CSV escaping traps, duplicate races, state deadlocks, and missing negative tests. | Read-Only on `campusflow/` src; may propose or write authorized tests only. |
| `reviewer-security` | *(Inherit)* | `inherit` | **Security & Least-Privilege Auditor**: Audits IDOR/auth bypass, CSV formula injection, secret exposure, prompt injection, path traversal, tool allowlists, and `semgrep`/`pip-audit` results. | Strictly Read-Only + deterministic scanners; no app writes. |
| `verifier-evidence` | *(Inherit)* | `inherit` | **Deterministic Gatekeeper & Evidence Curator**: Runs `pytest`, `ruff`, `scripts/verify_repo.py`, `agents-cli eval`, and validates `runs/<CR-ID>/` (`traceability.md`, `factory-run.json`). | Blocks workflow on any deterministic check failure; never fabricates evidence. |
| `monitor` | *(Inherit)* | `inherit` | **Swarm Stall Monitor**: Required whenever `swarm_monitor` is in the active skill list. | Loads `swarm_monitor`; posts only to break stalls. |

---

## 3. Standard Swarm Execution Pipeline

Follow this exact sequence for any non-trivial feature, factory milestone, or Change Request:

1. **Gate 0 — Intake & Ambiguity Check (`guardian-context`)**:
   - Inspect CR + `REQUIREMENTS.md` + `REPO_MAP.md`.
   - If policy is missing or ambiguous (e.g., `CR-005`), **STOP IMMEDIATELY** and escalate to the Human Product Owner.
2. **Stage 1 — Dual-Implementator Proposals & Adversarial Debate (`.agents/skills/dual-coder-debate/SKILL.md`)**:
   - Spawn `coder-carbon` (`model:"gemini-4-carbon-high"`) and `coder-hydrogen` (`model:"gemini-4-hydrogen-xhigh"`).
   - Both produce independent architectural/implementation proposals (or isolated `workspace:"share"` prototypes) without seeing each other's initial draft.
   - Run cross-critique + `debate-arbiter` synthesis -> record decision in `docs/debates/ADR-XXX-<slug>.md`.
3. **Human Gate 1 — Plan Approval (Product Owner + Tech Lead)**:
   - Present the synthesized plan + debate trade-offs to the human team. Wait for explicit `APPROVED` before landing production edits.
4. **Stage 2 — Scoped Implementation & Deterministic Verification (`verifier-evidence`)**:
   - Winning implementator lands scoped code + tests.
   - `verifier-evidence` executes `uv run python scripts/verify_repo.py` (`pytest` + `ruff` + contract checks). Any failure loops back to the implementator *before* review agents run.
5. **Stage 3 — Independent Flawlessness Council (`.agents/skills/code-flawlessness-review/SKILL.md`)**:
   - Run `reviewer-readability`, `reviewer-edge-cases`, and `reviewer-security` in parallel, strictly read-only, inspecting only requirements + git diff + verification logs (never coder chat logs).
6. **Human Gate 2 — Review Findings Triage (Human Reviewer)**:
   - Human Reviewer marks each finding `ACCEPTED`, `REJECTED`, `MODIFIED`, or `DEFERRED`.
   - Accepted/Modified blocking findings trigger scoped fix -> deterministic re-verification -> re-review.
7. **Stage 4 — Evidence Consolidation & Human Gate 3 (Release Manager)**:
   - Consolidate `runs/<CR-ID>/` (`traceability.md`, `factory-run.json`, all step reports) and sync `docs/context/CONTEXT_HUB.md`.
   - Maximum automated state: **`READY FOR HUMAN MERGE`**. Humans perform the final merge.

---

## 4. Quick Launch Snippet (Coordinator Reference)

When spinning up the Swarm on a new turn:
1. `swarm{action:"title", title:"CampusFlow Factory — <Milestone/CR>"}`
2. Add `coder-carbon` with `model:"gemini-4-carbon-high"` (`workspace:"share"` if editing files, `"inherit"` if design-only).
3. Add `coder-hydrogen` with `model:"gemini-4-hydrogen-xhigh"` (`workspace:"share"` if editing files, `"inherit"` if design-only).
4. Add `debate-arbiter`, `reviewer-readability`, `reviewer-edge-cases`, `reviewer-security`, and `verifier-evidence` as needed for the active stage.
5. Add `monitor` (`brief:"You are this swarm's stall monitor. Load the swarm_monitor skill and follow it. Post only to break a stall."`).
6. Output the exact `open_board` token on its own line at the end of the turn.
