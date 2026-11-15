---
name: dual-coder-debate
description: >-
  Executes a structured 3-round adversarial engineering debate between two
  distinct implementator models (Gemini 4 Carbon High vs. Gemini 4 Hydrogen XHigh)
  and synthesizes the winning or hybrid implementation via an independent Debate
  Arbiter. Use whenever choosing an architecture, state machine, tool contract,
  or non-trivial Change Request implementation.
---

# Dual-Coder Implementation Debate Protocol

Use this protocol so `coder-carbon` (`gemini-4-carbon-high`) and `coder-hydrogen` (`gemini-4-hydrogen-xhigh`) genuinely challenge each other's assumptions rather than echoing one design.

---

## 1. Divergent Priors (Why Carbon + Hydrogen?)

- **`coder-carbon` (`gemini-4-carbon-high`) — *The Pragmatic Minimalist***:
  - Optimizes for: smallest diff, highest readability, zero unnecessary abstractions, fast reviewer comprehension, strict `API -> Service -> Repository` boundaries, and low token/quota overhead.
  - Watch out for: under-handling subtle concurrency/SQLite edge cases or partial failure recovery.
- **`coder-hydrogen` (`gemini-4-hydrogen-xhigh`) — *The Deep-Reasoning Systems Hardener***:
  - Optimizes for: formal invariants, state-machine completeness, transactional atomicity, adversarial security boundaries, rate-limit (`429`) checkpoint recovery, and exhaustive edge-case coverage.
  - Watch out for: scope creep, over-engineering beyond `REQUIREMENTS.md`, or adding complexity that hurts maintainability.

---

## 2. Three-Round Execution Protocol

### Round 1 — Blind Independent Proposals (Parallel)
Brief `coder-carbon` and `coder-hydrogen` simultaneously on the exact same scoped problem and constraints.
- Neither agent sees the other's Round 1 proposal before posting.
- Each proposal MUST contain:
  1. **Core Design & Data/State Model** (exact files, classes, functions, schemas).
  2. **Boundary & Failure Handling** (how errors, invalid states, and edge cases behave).
  3. **Architectural & Security Proof** (compliance with `NFR-01`..`NFR-04` and least privilege).
  4. **Trade-offs & Self-Identified Weaknesses** (what this approach intentionally leaves out).

### Round 2 — Adversarial Cross-Examination (Parallel)
Point `coder-carbon` at `coder-hydrogen`'s Round 1 post (`#seq`), and `coder-hydrogen` at `coder-carbon`'s Round 1 post (`#seq`):
- `coder-carbon` hunts for: **scope creep, invented requirements, unnecessary files/classes, readability taxes, or Free-Tier quota waste** in Hydrogen's design.
- `coder-hydrogen` hunts for: **race conditions, unescaped inputs, broken state transitions, missing negative paths, security bypasses, or silent data corruption** in Carbon's design.
- Each may concede valid points cleanly—intellectual honesty beats defending a flawed idea.

### Round 3 — Arbiter Evaluation & Synthesis (`debate-arbiter`)
`debate-arbiter` reads Round 1 + Round 2 posts and evaluates both approaches on the **7-Criterion Weighted Rubric (100 pts)**:

| # | Criterion | Weight | Key Question |
| :- | :--- | :---: | :--- |
| 1 | **Requirements & AC Fidelity** | 20% | Covers 100% of AC without inventing policy or touching `REQUIREMENTS.md`? |
| 2 | **Architectural Integrity (`NFR-01`)** | 15% | Strict `API -> Service -> Repository` and Factory/Product separation? |
| 3 | **Edge-Case & State Flawlessness** | 20% | Survives boundary, duplicate, ordering, rollback, and malformed-input cases? |
| 4 | **Security & Least Privilege (`NFR-03`)** | 15% | Prevents IDOR, injection, path traversal, secret leaks, and over-privileged tools? |
| 5 | **Readability & Clean Practices** | 10% | Idiomatic Python 3.11+, typed, cohesive, easy to defend live in front of faculty? |
| 6 | **Scope Control & Diff Minimality** | 10% | Minimal blast radius; no gold-plating? |
| 7 | **Quota & Operational Resilience** | 10% | Survives Gemini Free Tier 429s, deterministic gates first, resumable state? |

---

## 3. Output Artifact: Binding ADR

Save every debate outcome to `docs/debates/ADR-<NNN>-<topic>.md` containing:
- Context & Problem Statement
- Summary of Proposal A (`coder-carbon` / Gemini 4 Carbon High)
- Summary of Proposal B (`coder-hydrogen` / Gemini 4 Hydrogen XHigh)
- Key Clashes from Cross-Examination
- Scored Rubric Table
- **Final Synthesized Decision** (Pure Winner or Hybrid: e.g., Carbon's minimal architecture + Hydrogen's atomic SQLite & state guards)
- Defense Talking Points (why alternatives were rejected—ready for faculty Q&A)
