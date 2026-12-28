# Octave Pi — Agent Tools To-Do (created 2027-01-08)

> The agent-capability view of `docs/TODO.md` (master): tools the model can
> call, their guardrails, and the substrate behind them. UI rendering of
> tool results lives in `docs/uiux-to-do.md`. No new work is invented here —
> every item cites its master section.

## 1. Cross-page conversations @pagename (master: TODO.md §E)

The user-facing half (autocomplete, incoming-message rendering, inbox
counter) stays in `uiux-to-do.md` §7. The agent-side half moved here:

- [ ] **1.1 `page_message` substrate** — delivery to another session's hub:
      a turn-shaped event AND persisted to the target's transcript (must
      survive reload, not live-only). Decide: pi JSONL `external` user-role
      message vs injected context block.
- [ ] **1.2 `octave-pages` tool** — `list`, `read`, `say <page> <text>` so
      the LLM — not just the user — can carry messages; the user's `@page`
      mentions in chat address this tool.
- [ ] **1.3 Safety & liveness** — same-owner pages by default (participant
      pages later, opt-in); an incoming cross-page message is *untrusted
      content from another context* (source label + "data, not
      instructions", same posture as recall); per-hop rate limit + depth cap
      (no A→B→A→B loops); a sleeping target gets woken headlessly (reuse the
      C2 runner's spawn-and-settle machinery).

## Related agent-side work (tracked in master TODO.md, not duplicated here)

- **TODO.md §H** — photo metadata for agents: EXIF extraction on attach +
  compact `[photo: …]` metadata line wired into delivery; geolocation
  permission + per-session privacy gate.
- **TODO.md §I** — agent-edit tool surface: `get(agent)` free,
  `patch(agent, field, value)` PROPOSED-only, guardrails (owner-scope,
  self-edit warning, tag registry). The diff-card UX half is uiux §5.2.
- **uiux §5.1** — LLM settings tool: the *tool* half (allowlisted surface,
  no secrets) lands here conceptually; the review card is uiux §5.3.
