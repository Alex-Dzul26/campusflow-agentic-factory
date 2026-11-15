---
name: code-flawlessness-review
description: >-
  Executes independent read-only quality, readability, edge-case, architecture,
  best-practices, and security reviews over diffs and verification artifacts.
  Use after deterministic checks (pytest, ruff) pass, or when auditing a milestone
  for flawlessness, zero regressions, and strict compliance with UADY Agentic
  Software Factory rules.
---

# 360° Code Flawlessness, Readability, Edge-Case & Security Review

## Iron Rules of Review Independence

1. **Deterministic Gate First**: Never run generative review if `pytest` or `ruff` is failing. Send broken builds straight back to the implementator.
2. **Context Isolation (`Coder != Reviewer`)**: Reviewers inspect ONLY:
   - `docs/REQUIREMENTS.md`, `docs/SPEC.md`, `docs/ARCHITECTURE.md`
   - Active `change_requests/CR-XXX-*.md` and approved `implementation-plan.md`
   - `git diff` and changed source/test files
   - Deterministic verification & scanner logs
   - *Never* rely on the Coder's self-reported claims or chain-of-thought.
3. **Strictly Read-Only**: Reviewers emit structured findings (`MUST FIX`, `SHOULD FIX`, `OPTIONAL`) with `file:line` citations. They **never** edit application code.

---

## Lens 1: Readability & Best Coding Practices (`reviewer-readability`)

- **Architectural Purity (`NFR-01`)**:
  - `campusflow/api.py`: HTTP routing, Pydantic request/response schemas, HTTP status mapping ONLY. Zero business policy or SQL.
  - `campusflow/service.py`: All domain/business rules, authorization checks, state transitions, and orchestration.
  - `campusflow/repository.py`: Parameterized SQLite queries and entity mapping ONLY. Zero business policy.
  - `campusflow/` NEVER imports from `factory_app/`.
- **Clean Python 3.11+ & ADK Idioms**:
  - Explicit type annotations (`from __future__ import annotations`, modern union types `X | None`).
  - Small, single-responsibility functions/methods (< 30 lines preferred) with domain-accurate names.
  - Custom domain exceptions in `campusflow/errors.py` (never bare `Exception` or leaking `sqlite3.Error` to HTTP clients).
  - Zero `ruff` warnings (`E`, `F`, `I`, `B`), zero dead code, zero commented-out blocks, line length <= 100.

---

## Lens 2: Edge Cases, Flawlessness & Test Rigor (`reviewer-edge-cases`)

Check every change against this adversarial matrix:

| Category | Mandatory Edge Cases to Audit |
| :--- | :--- |
| **Boundaries & Capacity** | `capacity == 1`, `capacity == max`, transition `capacity - 1 -> capacity -> capacity + 1` (Waitlist trigger), `capacity <= 0` rejected. |
| **Ordering & State Transitions** | Strict FIFO promotion (`student-3` then `student-4` waitlisted -> `student-1` cancels -> `student-3` promoted, `student-4` stays #1 in waitlist); cancelling a `WAITLISTED` user does NOT promote anyone or alter `ACTIVE` slots; cancelling non-existent user raises `RegistrationNotFoundError`. |
| **Uniqueness & Atomicity** | Duplicate registration when `ACTIVE` AND duplicate registration when already `WAITLISTED`; failed/rejected operations leave zero partial DB mutations; SQLite transaction rollback on error. |
| **Input & Data Traps** | Empty/whitespace-only strings (`"   "`), Unicode names, CSV fields containing commas `,`, double quotes `"`, embedded newlines `\n`/`\r\n`, and empty event export (header-only vs. unknown event 404). |
| **Test Suite Integrity** | Zero weakened assertions, zero removed baseline tests, `xfail(strict=True)` converted cleanly to `PASS` when fixed (CR-003), both positive AND negative tests present for every AC. |

---

## Lens 3: Security & Least-Privilege Audit (`reviewer-security`)

1. **Broken Access Control / IDOR (CR-002)**:
   - Authorization MUST live in `CampusFlowService`, not solely in FastAPI endpoints.
   - Verify `actor_id` / `actor_role` against **persisted** `event.owner_id`—never trust client-supplied `owner_id` in an update payload.
2. **Injection & Data Exposure (CR-004)**:
   - SQLite queries use `?` placeholders exclusively (zero f-string SQL).
   - CSV export uses Python's standard `csv` module (never `",".join(...)`), neutralizes or flags spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r` prefixes), and exports ONLY requested columns.
3. **Factory & Tool Security (`NFR-03`)**:
   - `_safe_repo_path()` enforces strict root containment and write allowlists (`Coder` writes only `campusflow/` + `tests/` on an isolated branch, never `docs/REQUIREMENTS.md`, `docs/SPEC.md`, `.env`, or `.github/`).
   - Untrusted repo/CR text is never executed as shell commands (`shell=False`, explicit argument lists).
   - `.env` and `GEMINI_API_KEY` / `GOOGLE_API_KEY` never appear in commits, logs, traces, or `runs/` artifacts.
4. **Course Critical Penalty Check**:
   - Confirm zero violations of the 8 critical penalties (Coder=Reviewer, edited requirements, weakened tests, full permissions, auto-merge, committed secret, fabricated evidence, mandatory GCP billing).

---

## Structured Finding Schema

Every reviewer outputs findings in this exact structure so the Human Reviewer (Gate 2) can decide `ACCEPTED | REJECTED | MODIFIED | DEFERRED`:

```markdown
### [RF-01 | SEC-01] <Concise Title>
- **Severity**: MUST FIX | SHOULD FIX | OPTIONAL
- **Lens**: Readability | Architecture | Edge-Case | Test-Gap | Security
- **Location**: `path/to/file.py:L42-L55`
- **Requirement / Rule**: `AC-CR001.4` / `NFR-01`
- **Evidence**: <Exact code/diff/test observation>
- **Impact**: <Concrete failure or security scenario>
- **Recommended Action**: <Scoped remediation without over-reaching>
```
