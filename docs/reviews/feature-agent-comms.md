# Review — feature/agent-comms

**Verdict: APPROVE** (minor findings, no blockers)

Branch cut from `develop` (`7e93944`); 11 files, +781/-11. Purpose:
agent-to-agent messaging (AM #5 write-side) — `send_agent_message` +
`read_agent_inbox` on the recall channel, with durable inbox rows and
spawn-time delivery into the recipient's prompt.

## Judgement vs intent (TODO Agent Manager #5)

- **Durable, not live.** Rows in `agent_messages`; delivery is
  (a) auto-injected at the recipient's next local spawn
  (`runtime.py` `_transport_for`, inbox block) and (b) readable
  mid-session via `read_agent_inbox`. Tool docstrings state this plainly
  so LLMs don't expect push. Matches "agents request/receive from each
  other" without a live-bus dependency.
- **Self-contained handoff notes.** Send-side cap 4000 chars
  (`BODY_MAX_CHARS`, enforced in `AgentInboxStore.send` before any write),
  render-side re-cap 2000 per note (`RENDER_MSG_CHARS`) so a backlog of
  long notes can't eat the prompt budget; spawn feed capped at 8 oldest-first.
- **Optimistic delivery, pinned.** `mark_injected` runs only AFTER the
  transport object exists (`runtime.py`, post-`build_spawn_plan`), and is
  best-effort on its own session — a failed spawn keeps notes pending for
  the next one. Pinned by `test_transport_for_injects_pending_agent_inbox`
  (argv contains the note; `mark_injected` called exactly once with that
  id).
- **Addressing contract mirrors list_agents.** Exact name → casefolded →
  id; unknown names error WITH the valid roster (`AgentNameError.valid`),
  so an LLM can self-correct in one round trip. Pinned:
  `test_send_unknown_to_lists_valid`, `test_resolve_by_id_and_casefold`.
- **Sender attribution.** Named agent or `assistant` (default chat);
  recipient always sees who wrote it. Pinned by both send tests.
- **History survives deletion.** `from_agent_id` / `to_agent_id` FKs on
  `agents.id` with `ON DELETE SET NULL` in BOTH the model
  (`models/messaging.py:37,40`) and migration `c4a7e2b9d1f3` (lines 38-39);
  `from_name` / `to_name` denormalized labels keep rows readable after the
  agent row disappears. Same posture as sessions.agent_id precedent.
- **Spawn wiring is local-only by design.** Runner/device homes bake their
  own config and are untouched (they can still read inboxes mid-session);
  pinned implicitly — the whole existing runner test suite passes.

## Verified independently (not just test-suite green)

- Migration up AND down on a scratch sqlite DB: `upgrade head` applies
  `c4a7e2b9d1f3`, `downgrade -1` removes it cleanly.
- ruff vs develop baseline: **zero new findings** (develop carries 90
  pre-existing; this branch nets -3 by fixing unused imports in files it
  touched). mypy vs baseline: new code clean after fixing two real errors
  found in review (`Result.rowcount` on untyped result → `len(ids)`;
  `str | None` into `resolve(str)` → local `target`/`sender` narrowing).
- Full suite: **975 passed** (was 948 pre-branch: +27 new, incl. the two
  spawn-wiring tests in test_pi_runtime).
- `SessionStore.get_session_agent_id` already exists on develop
  (`session_store.py:376`) — no hidden dependency added.

## Findings

1. **LOW — casefold-colliding agent names resolve silently.** The registry
   has no name-uniqueness guard, so "Builder" and "builder" could both
   exist; `resolve()`'s exact-name step returns whichever row the DB
   yields first. Pre-existing registry gap (create_agent doesn't enforce
   uniqueness either), now surfaced through messaging. Follow-up:
   casefold-uniqueness check in `AgentDefinitionStore.create` and/or an
   ambiguity error in `resolve`. Not a blocker — household has 2 agents,
   both distinct.
2. **INFO — `read_agent_inbox` previews are capped at 200 chars** per line
   while spawn injection shows up to 2000. Intentional (compact list view
   vs full handoff), but the docstring doesn't say so; add a half-line if
   anyone is confused by truncation in the tool view.
3. **INFO — household-global scoping, for the record.** `agent_messages`
   has no `user_id`: agents are household-global definitions
   (`models/core.py:84-87`: "it never owns data"), consistent with
   list_agents/create_agent surfaces. Any member can address any agent;
   inboxes are per-agent, not per-user. Deliberate parity, noted so a
   future multi-household split remembers the join path is via agents.
4. **INFO — concurrent same-agent spawns double-inject.** Two sessions of
   one agent starting while a backlog is pending each get the notes;
   stamping is idempotent (UPDATE by id), so no state corruption — just a
   repeat read, which is harmless for handoff notes. Accepted semantics.

## Docs

- Tool docstrings are the contract and are accurate (caps, delivery
  timing, sender rules). Bridge schemas (`octave-recall-bridge.js`) match
  the server signatures: `send_agent_message(to_name, message, from_name?)`,
  `read_agent_inbox(agent_name, limit=15)`.
- TODO.md Agent Manager #5 (write-side) and agent-tools-to-do.md inbox
  line: tick at merge.

## Gate posture

develop's CI is red on pre-existing debt (ruff 90 / mypy 141 findings,
present at `7e93944`); this branch adds none. Recommend the same
"no new findings" convention as previous merges; a separate
`chore/lint-baseline` sweep is the right vehicle for the 90/141.

**Merge: yes.** Deploy to thought/chat.rhythmichome.xyz after merge;
verify `send_agent_message` + `read_agent_inbox` appear in the running
image's device bundle and round-trip a note between two agents live.
