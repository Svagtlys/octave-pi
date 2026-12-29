# Review — feature/agent-editing-tools

**Verdict: APPROVE** (minor findings, no blockers)

Branch cut from `develop`; 3 files, +355/-5. Purpose: LLM-facing
`update_agent` + `delete_agent` on the recall channel, per
docs/agent-tools-to-do.md §2.1+§2.2 and docs/TODO.md §I.

## Judgement vs spec (agent-tools-to-do.md §2.1/§2.2 + Acceptance)

- **Owner gating BEFORE reading the target — both tools.** Role check
  (`server.py:336`, `server.py:402`) runs before `store.get`, so a
  non-owner gets the same generic "owner-only" string whether or not the
  id exists. No enumeration/leak via not-found or confirm paths (the
  not-found message echoes only the caller-supplied id, never a name).
- **First delete call writes nothing.** `if not confirmed:` branch
  (`server.py:414`) returns before any write; no flush/commit on that
  path. Confirmed by `test_delete_agent_two_step`.
- **Unknown tags rejected WITH the valid list** (`server.py:355-363`),
  incl. a "none defined yet" fallback. Matches the existing 422 registry
  path (TODO §I) and REST `_require_known_tags`.
- **Never renames/recreates; created_at preserved.** No `name` param;
  `update_definition`/`update_assignments` (agent_store.py) never touch
  `created_at`; pinned by `test_update_agent_prompt_and_tags_preserves_timestamps`.
- **Acceptance line (parity + 3 test categories) — met:** non-owner
  blocked (both tools), bad tag rejected (with list), timestamps
  preserved. Sessions keep history via FK `SET NULL`
  (d5a8c1e3f0b2 `ondelete='SET NULL'`), pinned by
  `test_delete_agent_keeps_session_history`.
- **Self-edit note (TODO §I guardrail) — present:** update result carries
  "If this is your own definition, note that the new prompt takes effect
  in your own context from that turn" (`server.py:379`).

## Findings

1. **LOW — delete can surface a raw IntegrityError when the agent has
   live `agent_instances`** (FK `RESTRICT`, f3b9a2c6d4e8:38).
   `delete_agent` (server.py:417-420) doesn't catch it; the LLM gets an
   unhandled error string (no write lands — flush/commit rolls back).
   Pre-existing on the REST side: `routes/agents.py:219-240` docstring
   advertises a 409 "while any instance serves a session" gate the code
   never implements. Parity between the two paths is exact; consider a
   shared app-level 409 check in a follow-up.
2. **LOW — no test that non-owner probing leaks nothing.** Owner gate
  structurally precedes existence checks (verified in code), but a test
  asserting the member gets "owner-only" (not "not found") for a bogus id
  would pin it. Nice-to-have, not required by the Acceptance line.
3. **INFO — TODO.md §I's stricter posture (PROPOSED-only writes, diff
   card, "no silent writes") is met only as far as the to-do doc allows:**
   the in-tool two-step confirm is the interim control; the diff-card UX
   is explicitly deferred to uiux §5.2 (agent-tools-to-do.md §2 preamble).
   Worth re-noting at merge that §I's card/approval-record items stay open.
4. **INFO — doc sync:** §2.1/§2.2 checkboxes (agent-tools-to-do.md) and
   the tool-surface line (TODO.md §I) are left unchecked in-branch;
   tick them at merge. No other docs needed (tool docstrings are the
   contract and are accurate — full-replace semantics for model_tags,
   ""-clears-prompt, both stated).

## Parity vs routes/agents.py

- 404 missing: `AgentNotFoundError` → "agent not found" (both tools). ✓
- 409 default: `octave-default` refusal mirrors REST (server.py:413 vs
  agents.py:229). ✓
- SET NULL on sessions: matches FK, tested. ✓
- Automations: FK `SET NULL` (d45618e25466:29) — docstring "automations
  bound to it lose the binding" is accurate. ✓
- `update_agent` on `octave-default` is allowed, as is REST PATCH (no
  default gate there). ✓

## Security

- Cross-owner delete/update: impossible — single `require_owner`-equivalent
  gate on the requester (device bridge resolves the device's assigned
  user; a member-assigned device is blocked).
- Name/identity disclosure to non-owners: none — owner check precedes any
  row read in both tools.
- Two-step confirm is advisory by nature (LLM can self-confirm); that is
  the accepted interim posture per TODO §I/agent-tools-to-do.md, not a
  code gap here.

## Scope creep

None. Devices dispatcher gains exactly the 2 entries (devices.py:314-315);
test file gains the 12 tests + registration-shape asserts (schemas:
`update` required `[agent_id]`, `delete` required `[agent_id]`,
`confirmed` optional — correct).

## Test adequacy

12 new tests cover every Acceptance item plus cascade safety and the full
create→update→confirm→delete round-trip over the device bridge
(`test_device_recall_update_and_delete`). Adequate; see finding 2 for the
one cheap extra.

## SPOT-CHECKS (for Momo)

Auth/permission change (two new owner-gated write tools) + a destructive
op (hard delete) — both on the human-required list per WORKFLOW.md:
(1) read the `update_agent`/`delete_agent` docstrings + confirm-message
wording, (2) live-run the two-step delete once on a throwaway agent via
the recall channel, (3) confirm the "self-edit" note in the update result
reads right. Everything else ships on green gate (pre-computed:
19 passed targeted, full repo gate GREEN).
