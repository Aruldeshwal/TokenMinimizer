# CLI Agent Adapters

The build prompt is written to be agent-agnostic. This file explains how to install it into each common CLI agent so the agent reads it automatically, and lists the behavioural differences worth knowing.

## 1. What Every Agent Needs

Regardless of tool, the agent must have:

1. **The contract** — `docs/CLI_BUILD_PROMPT.md` (the full prompt).
2. **The specifications** — the documents listed in its §3.
3. **Persistent project rules** — a root instruction file the agent reads on every session.
4. **A progress ledger** — `docs/progress_tracker.md`, so a fresh session knows where to resume.
5. **A verification habit** — the gate commands, so "done" means "command passed".

Items 1–2 and 4–5 already exist. Item 3 is the adapter file below.

---

## 2. Claude Code — `CLAUDE.md`

Create `CLAUDE.md` at the repository root:

```markdown
# TokenMinimizer — Claude Code Instructions

You are building TokenMinimizer. The operating contract is `docs/CLI_BUILD_PROMPT.md`.
Read it, then `docs/data_schemas.md`, `docs/recommendation_rules.md`,
`docs/scoring_model.md`, and `docs/api_contract.md` before editing code.

## Hard rules
- Never store prompt or completion text. Token counts and salted hashes only.
- Recommendation IDs are deterministic: rec_ + sha256(rule_type|service|resource)[:10].
- Never reset status, basis, or audit rows during ingestion.
- Savings never double count; overlapping rules use basis = incremental_to:<id>.
- Detectors are pure functions: no network, no clock, no DB writes.
- Advisory only. No mutating AWS calls, ever.
- Thresholds live in backend/config/rules.yaml, never inline in a detector.
- Frontend numbers come from the API. No hardcoded KPIs.
- Do not add auth, tenancy, or extra docs without asking.

## Workflow
- Work one phase at a time. Stop at each gate and report using the format in
  `docs/CLI_BUILD_PROMPT.md` section 10.
- Run the gate command before claiming completion.
- Update the affected doc in the same change when behaviour deviates, and add an ADR.
- Keep commits conventional: feat(engine|api|ui|data|docs|test): <imperative>.

## Useful commands
- `make data` — regenerate the deterministic dataset
- `make api` — run FastAPI on :8000
- `make web` — run Next.js on :3000
- `make test` — backend tests
- `make lint` — ruff + tsc
- `make demo` — full stack
```

Optional `.claude/commands/` shortcuts:

| Command | Contents |
|---|---|
| `gate.md` | `Run the verification gate for the current phase in docs/CLI_BUILD_PROMPT.md section 8 and report results in section 10 format.` |
| `review.md` | The review prompt from `docs/CLI_PHASE_PROMPTS.md`. |
| `resume.md` | The recovery prompt from `docs/CLI_PHASE_PROMPTS.md`. |

---

## 3. OpenAI Codex CLI — `AGENTS.md`

Codex reads `AGENTS.md` from the repository root. The same content as `CLAUDE.md`, with two adjustments: state the shell commands explicitly (Codex works best with concrete commands) and remind it that file edits should be small and verifiable.

```markdown
# TokenMinimizer — Agent Instructions

Read `docs/CLI_BUILD_PROMPT.md` first. It is the operating contract.
Then read `docs/data_schemas.md`, `docs/recommendation_rules.md`,
`docs/scoring_model.md`, `docs/api_contract.md`.

## Invariants (tests enforce these)
1. No prompt/completion text anywhere.
2. Deterministic recommendation IDs.
3. Re-ingestion preserves decisions and audit rows.
4. priority = savings x confidence/100 x impact multiplier.
5. No double-counted savings; use basis = incremental_to:<id>.
6. Detectors are pure; no network, clock, or DB writes.
7. Advisory only; no AWS mutation.
8. Deterministic dataset with seed=42.
9. UI reads every number from the API.

## Commands
- `python backend/scripts/generate_mock_data.py`
- `uvicorn main:app --reload --port 8000`  (run from backend/)
- `npm run dev`  (run from frontend/)
- `pytest backend/tests -q`
- `ruff check backend`
- `cd frontend && npm run build`

## Process
Work phase by phase from `docs/CLI_BUILD_PROMPT.md` section 6. After each phase,
run its gate command and report in section 10 format. Do not proceed without `continue`.
Prefer small patches; explain each file change in one line.
```

---

## 4. opencode

opencode reads `AGENTS.md` and supports project configuration plus skills.

`opencode.json` (project root):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "instructions": [
    "docs/CLI_BUILD_PROMPT.md",
    "docs/data_schemas.md",
    "docs/recommendation_rules.md",
    "docs/scoring_model.md",
    "docs/api_contract.md"
  ],
  "permission": {
    "bash": {
      "git push*": "ask",
      "rm -rf*": "ask",
      "aws *": "deny"
    }
  }
}
```

The `aws` deny is intentional: the prototype must never touch AWS. Add `"edit": { "docs/**": "ask" }` if you want to review documentation edits, since the agent is allowed to update docs when a deviation is justified.

Recommended: add a skill file at `.opencode/skills/finops-rules/SKILL.md` that restates the eleven rule IDs and their thresholds, so a detector edit does not require re-reading the full rules document.

---

## 5. Cursor CLI — `.cursor/rules`

```markdown
---
description: TokenMinimizer build rules
globs: ["backend/**", "frontend/**"]
alwaysApply: true
---

Read docs/CLI_BUILD_PROMPT.md before editing. Non-negotiables:
- no prompt text anywhere; hashes only
- deterministic recommendation IDs
- re-ingestion never resets status/basis/audit
- savings never double count (basis = incremental_to:<id>)
- pure detectors; no network, clock, or DB writes
- advisory only; no AWS calls
- thresholds from config/rules.yaml only
- UI numbers from the API only
Run the phase gate before claiming completion.
```

---

## 6. Generic Agent (no config file support)

If the tool has no instruction file, prepend this to every session:

```text
Project: TokenMinimizer (FinOps + AI spend optimization prototype).
Contract: docs/CLI_BUILD_PROMPT.md — read it fully before acting.
Specs: docs/data_schemas.md, docs/recommendation_rules.md, docs/scoring_model.md,
docs/api_contract.md, docs/ui_ux_specification.md.
Progress: docs/progress_tracker.md.

Hard rules: no prompt text; deterministic IDs; preserve decisions on re-ingest;
no double-counted savings; pure detectors; advisory only; thresholds from rules.yaml;
UI numbers from the API; stop at each phase gate and report.

Current phase: <N>. Run its gate command, then report in the contract's section 10 format.
```

---

## 7. Behavioural Differences to Expect

| Agent | Strength | Watch for | Mitigation |
|---|---|---|---|
| Claude Code | Strong multi-file refactors, follows long specs | May over-edit docs or add unrequested files | `CLAUDE.md` "do not add docs without asking"; review diffs |
| Codex CLI | Precise small patches, good at tests | Tends to stop early without running gates | Require gate output verbatim in the report |
| opencode | Parallel subagents, skills, explicit permissions | Subagents may drift from the spec | Keep `instructions` list explicit; deny `aws` |
| Cursor CLI | Fast inline iteration | Weaker at long multi-phase plans | Drive with phase prompts, not the full contract |
| Generic | Predictable | Loses context across sessions | Recovery prompt + `progress_tracker.md` |

## 8. Rules for Any Agent Working in This Repo

1. **Read before write.** No file edit without having read the relevant spec section in the current session.
2. **One phase per turn.** Cross-phase work hides regressions.
3. **Gate or it did not happen.** A phase is complete only when its command ran and passed.
4. **No silent stubs.** A detector returning constants to satisfy a test is grounds for rejecting the whole change.
5. **Docs and code move together.** A deviation without a doc update and ADR is a defect.
6. **Never touch `data/` or `state/` in commits.** They are generated.
7. **Ask only about visible behaviour.** Library choices and file placement inside the approved layout are the agent's call.
