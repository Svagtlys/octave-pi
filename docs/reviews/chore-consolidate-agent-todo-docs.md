# Review — chore/consolidate-agent-todo-docs

Fresh-context review per `docs/WORKFLOW.md` step 3. Diff: `develop...chore/consolidate-agent-todo-docs` (single commit `aa83f93`, 2 files, docs-only).

## Verdict: **APPROVE**

## Nothing lost (item-by-item vs `git show 8dae43d:` of both old files)

- Old `agent-tools-to-do.md`: all 3 checkboxes (1.1–1.3 cross-page) present verbatim as §1; Related §H photo + uiux §5.1 LLM-settings pointers kept; TODO.md §I pointer merged into §2 (see F1); header semantics + "no new work invented" rule preserved.
- Old `agent-capability-to-do.md`: 17 items → 16 renumbered as checkboxes (§1→2, §2→3, §3→4, §4→5, §5→6, §6.1→7.1), old §6.2 (develop sync) converted to a §0 shipped bullet — the one stated exception, matches commit message. All 5 Acceptance paragraphs survive. §0 shipped list: all 4 bullets survive (only "POST/GET /api/mcp-servers" trimmed to the route).
- Checkbox tally: 20 original items = 19 checkboxes + 1 shipped bullet. ✓
- Internal cross-refs renumbered correctly: §0 "§4 builds on this" ✓, §4 goal "(§0)" ✓, §5 acceptance "once §6 lands" ✓, suggested order "§4 splits…" / "7.1 folded in…" ✓.

## Workflow checks

- **Correctness vs stated purpose:** all five transformations verified — cross-page kept verbatim as §1; direction backlog renumbered §2–7; TODO.md §I pointer merged into §2; photo/LLM-settings kept in Related; develop-sync moved to §0. ✓
- **Scope creep:** none. Only the two doc files touched; the two additions (canonical-repo shipped bullet, "§1 is independent" order note) directly serve the consolidation.
- **Tests:** N/A — docs-only change, no code path.
- **Security/permission surface:** no code, no auth change. Owner-gating language in the doc is consistent with WORKFLOW.md's mandatory spot-check list and shipped recall tools.
- **Doc sync:** `uiux-to-do.md` §7 exists (line 117) and its back-reference to `agent-tools-to-do.md §1` still points at the cross-page section ✓. No stale references to the deleted file anywhere in the repo (only the intentional "formerly …" provenance note, line 4). uiux §5.1/§5.2/§5.3 all exist ✓.

## Findings

1. **LOW** — `docs/agent-tools-to-do.md:51-53` — the TODO.md §I pointer merged into §2 dropped the old guardrail summary "(owner-scope, self-edit warning, tag registry)" that the old Related bullet carried. Details still live in TODO.md §I and uiux §5.2, and §2's header cites "master: TODO.md §I", so it's resolvable — optional: re-add the parenthetical to §2's intro.
2. **LOW** — `docs/agent-tools-to-do.md:2-11` — the old capability header's cross-pointer ("uiux §6 'Artifacts & drawing staircase' is the UX side of our §4–5") was dropped rather than renumbered (artifacts are now §5–6). Generic uiux pointer remains. Optional: add "uiux §6 is the UX side of §5–6".
3. **INFO** — `docs/agent-tools-to-do.md:26-28` — new §0 bullet ("Canonical repo moved to Svagtlys/octave-pi … prod deploys rsync from the dev box (2026-12-28)") is new factual content standing in for old §6.2's decision text. Consistent with the commit message and WORKFLOW.md's develop-is-integration-point stance; the deploy detail just isn't verifiable from this diff.

## SPOT-CHECKS (for Momo)

No auth/permission changes, no destructive ops, no secrets, no money — docs-only merge; nothing on the mandatory list except: confirm finding 3's "rsync from the dev box" shipped framing is accurate, and optionally restore the two dropped cross-pointers (F1, F2). Everything else ships on green gate + this review.
