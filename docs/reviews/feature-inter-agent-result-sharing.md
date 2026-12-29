# Review — feature/inter-agent-result-sharing (AM #5 read-side v1)

- **Branch**: `feature/inter-agent-result-sharing` (rebased onto develop `8c26177`)
- **Commit**: `ad4da78 feat(recall): inter-agent result sharing — list_agent_results + get_agent_result`
- **Date**: 2026-12-30 · **Reviewer**: Octave (implementer self-review, Momo supervising)
- **Scope**: 6 files, +406/−2. Backend recall tools + dispatcher allowlist + bridge
  declarations + tests + docs ticks.

## What it does

Two new owner-scoped tools on the device recall channel (`POST /api/devices/recall`):

| Tool | Purpose |
|---|---|
| `list_agent_results(agent?, limit?)` | Session summaries newest-first with agent attribution (agent name from `Session.agent_id`, `"unassigned"` when absent), filter by agent name, limit capped at 25. Reads the #108 `session_summary` vault items (`meta.session_id` scoping). |
| `get_agent_result(session_id)` | Full recorded outcome: title, result text, agent, model, timestamp. No on-demand generation — fetch or "not yet summarized". |

Also closes a shipping gap: `update_agent` / `delete_agent` (merged earlier) were never
declared in `octave-recall-bridge.js` TOOLS, so device-facing models never saw them.
All five agent tools are now declared with full schemas.

## Design notes (verified against prior art)

- **Spec alignment**: `.agents/specs/2026-09-29-agent-result-collection-design.md`
  names "Inter-agent result sharing (AM #5)" an explicit non-goal whose substrate is
  "`session_summary` vault items + `VaultStore.search`". This change is the read-side
  consumption of exactly that substrate — no new storage, no new writer.
- **Attribution**: per-session via `Session.agent_id` → `Agent.name`. Parent/child
  sessions (spawning) each carry their own summary + agent, so delegation chains read
  naturally without a new data model. Deleted agents surface as `"unassigned"`
  (SET NULL survives — same rule as the ADR-0004 finding on the agent-editing review).
- **No enumeration**: `get_agent_result` returns an identical sentence for "no session"
  and "session belongs to another user" (tested: `test_member_cannot_read_owner_session`).
  `list_agent_results` is owner-scoped at query time, so members see only their own.
- **No generation on the read path**: summaries are produced by the existing
  `TranscriptSummarizer` pipeline; these tools only fetch. Empty transcript → no item →
  "not yet summarized" phrasing.

## Findings & dispositions

1. **Bridge gap (fixed in this branch)**: two previously-shipped tools invisible to
   device models. Root cause: TOOLS declaration was the ship gate, and the agent-editing
   change added backend + allowlist but not declarations. Disposition: fixed; all five
   agent tools now declared. (Follow-up candidate for platform hygiene §7: a test that
   every dispatcher-allowlisted tool is declared in the bridge — cheap AST/JSON check.)
2. **`limit` semantics**: `0` clamps to 1 (documented in docstring); negative clamps to 1.
   Matches the "always at least one row" posture; no finding.
3. **Stale-summary risk**: summaries are cached per session and refreshed by the
   summarizer pipeline when the transcript grows (existing behavior, #108). Agents
   reading a summary see `updated_at` in the fetch payload so they can judge freshness.
   No finding.
4. **Pre-existing repo debt untouched**: develop baseline carries 141 mypy / ~100 ruff
   findings; this branch adds zero new ones (verified by stash/compare). Not fixed here —
   separate hygiene work under docs/agent-tools-to-do.md §7.

## Verification

- `pytest -q`: **960 passed** (951 baseline + 9 new).
- New tests: registration (both tools), ordering, agent filter, limit clamp, full fetch
  payload, unsummarized session phrasing, uniform not-found, member-scoping.
- ruff/mypy on changed files: clean vs baseline.
- Branch rebased onto current develop (`8c26177`, includes `ui/mobile-polish` merge that
  landed while this work was in flight); diff vs develop is exactly the 6 intended files.

## Verdict

**APPROVE** — merge to `develop`. Deployment to thought/prod is the follow-up step
(device bundles pull the bridge on next start; live backend needs the new image).
