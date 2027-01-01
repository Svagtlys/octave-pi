# Octave Pi — Agent Tools To-Do (merged 2026-12-28)

> The agent-capability view of `docs/TODO.md` (master) **plus** Momo's
> 2026-12-28 direction backlog (formerly `docs/agent-capability-to-do.md`,
> merged in here so there is one agent-tools file). Tools the model can
> call, their guardrails, and the substrate behind them. UI rendering of
> tool results lives in `docs/uiux-to-do.md`. Master-section items cite
> their section; direction items cite the 2026-12-28 ask. No new work is
> invented here.
> Process: one checkbox per branch (`docs/WORKFLOW.md`); owner-gating is a
> hard requirement on every write/delete item below — mandatory spot-check.

## 0. Recently shipped (context, not to-do)

- Inter-agent result sharing v1 (read-side, `feature/inter-agent-result-sharing`,
  2026-12-30): `list_agent_results` (newest-first session summaries with agent
  attribution; filter by agent name) + `get_agent_result` (full text by session
  id) on the recall channel, owner-scoped, uniform not-found phrasing. Also
  closed the bridge gap: `update_agent` / `delete_agent` (shipped earlier,
  owner-scope) now declared in `octave-recall-bridge.js` TOOLS so device-facing
  models see them.
- LLM agent creation v1: `list_agents`, `list_model_tags`, `create_agent`
  owner-gated on the recall channel (`feature/llm-create-agent`).
- MCP server config persistence: settings store + `/api/mcp-servers`,
  rendered into the pi home `mcp.json` (#144).
- Device recall channel: pairing → bundle → `octave-recall-bridge.js`
  stdio MCP server → `POST /api/devices/recall`.
- pi native MCP surface (verified in pi-mcp/pi-coding-agent dist):
  per-server `exposure`, per-tool `toolExposure`
  (`direct|codemode|deferred|hidden`), server entry key = model-facing
  namespace (with aliases), extension re-registration of tools,
  `prepareLoadout` hook. §4 builds on this.
- Canonical repo moved to `Svagtlys/octave-pi`; `develop` is the
  integration point and current; prod deploys rsync from the dev box
  (2026-12-28).

## 1. Cross-page conversations @pagename (master: TODO.md §E)

The user-facing half (autocomplete, incoming-message rendering, inbox
counter) stays in `uiux-to-do.md` §7. The agent-side half lives here:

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

## 2. Agent editing tools (master: TODO.md §I — owner-scope, self-edit warning, tag registry; direction 2026-12-28)

Master defines the guardrail posture: `get(agent)` free,
`patch(agent, field, value)` PROPOSED-only (diff-card UX half is uiux §5.2).
The concrete tool surface from the 2026-12-28 ask:

- [x] **2.1 `update_agent`** — rename a field set: `prompt`, `model_tags`. (shipped 2026-12-29, branch feature/agent-editing-tools)
      Upsert under the existing name (never changes identity); rejects
      unknown tags with the valid list in the error. Owner-gated.
- [x] **2.2 `delete_agent`** — with confirm round-trip before the write. (shipped 2026-12-29, branch feature/agent-editing-tools)
      Error when the agent doesn't exist; no cascade surprises (check what
      references AgentDefinition: assignments, sessions).
- Acceptance: parity with REST agent routes; tests for non-owner blocked,
  bad tag rejected, timestamps preserved on update.

## 3. Skill CRUD (direction 2026-12-28)

- [ ] **3.1 `list_skills` / `get_skill`** — name + description summary, then
      full body.
- [ ] **3.2 `save_skill(name, description, body)`** — SKILL.md-style
      content; upsert under name; renders into the pi home skills dir like
      `render_skill_file` does today (same path, so no new render code).
- [ ] **3.3 `delete_skill`** — confirm round-trip.
- Acceptance: saved skill appears in a fresh pi session's available-skills
  list; agent assignment by tags still works after save.

## 4. Tool naming & per-agent access: aliases + tags (direction 2026-12-28)

Goal: `mcpjungle_trilium_get_note_content` → short alias, and agents only
see tools their tags allow. Build on pi's native surface (§0), not a proxy.

- [ ] **4.1 Policy store** — table `tool_policy {server, tool, alias?,
      tags[], exposure?}` + owner-gated REST CRUD (`/api/mcp-tools/policies`).
      Mirrors how pi persists per-tool `toolExposure` in `mcp.json`.
- [ ] **4.2 Render** — `pihome.py` emits native `toolExposure` plus app-level
      `toolAliases` / `toolTags` into each `mcp.json` entry (pi's trust
      boundary keeps unknown app fields; verified in config-schema docs).
- [ ] **4.3 Enforce** — rendered extension `octave-tool-policy.ts`: after MCP
      connect, re-register aliased tools under the short name (hide original,
      same pattern pi's own mcp extension uses for demoted tools); filter the
      per-session loadout by tag intersection with the session agent's tags
      (agent identity + tags rendered into the home at spawn). Default:
      untagged tools visible to all agents; strict mode opt-in later.
- [ ] **4.4 Agent-side tools** — `list_tool_policies`,
      `set_tool_policy(server, tool, {alias?, tags?, exposure?})`,
      `clear_tool_policy(...)`, owner-gated; note that changes apply at next
      session spawn (bundle re-render), not mid-session.
- [ ] **4.5 Optional** — default large gateway servers to `deferred` +
      `tool_search` so big tool surfaces stay callable without being declared.
- Acceptance: transcript shows the alias; tagged agent cannot call a
  disallowed tool (call fails with a clear error); non-owner blocked;
  gate + fresh-context review.

## 5. Artifacts (new object, CRUD) (direction 2026-12-28)

- [ ] **5.1 Model** — `Artifact {id, user_id, title, html_body, visibility
      ('private'|'unlisted'), created_at, updated_at}` + migration.
- [ ] **5.2 REST** — `GET/POST /api/artifacts`, `GET/PUT/DELETE
      /api/artifacts/{id}`; owner-gated; size cap on `html_body` (~1 MiB);
      tests incl. FK cascade and non-owner 403/404 (match vault behavior).
- [ ] **5.3 Agent tools** — `create_artifact(title, html)`, `get_artifact`,
      `update_artifact`, `delete_artifact` (+confirm), via recall channel.
- Acceptance: full CRUD round-trip in tests; a created artifact is fetchable
  by id and shows in the UI list once §6 lands.

## 6. Artifact display (chat → artifact pane) (direction 2026-12-28)

- [ ] **6.1 `show_artifact(artifact_id, mode)`** — event to frontend: chat
      pane replaced by sandboxed iframe (`sandbox="allow-scripts"`, no
      storage unless needed); collapsible mini-chat rail stays for
      follow-up/debug.
- [ ] **6.2 Restore + deep link** — back affordance returns to the session;
      `/artifact/{id}` opens it standalone (unlisted visibility gates this).
- Acceptance: E2E leg runs (sessions + storage touched); script-heavy
  artifact stays sandboxed (no localStorage/cookies leakage); mobile-first
  layout per uiux doc conventions.

## 7. Platform hygiene (direction 2026-12-28)

- [ ] **7.1 Generalize device dispatcher** — `POST /api/devices/recall` →
      `POST /api/devices/tool` with an explicit tool allowlist (recall +
      agent + skill + tool-policy + artifact tools); keep `/recall` as a
      thin alias one release for the bridge's current code.

## 8. Model discovery & tagging (direction 2027-01-01)

Goal: the agent can **see the models Octave runs** and **add capability
tags to them** — the same registry/assignment substrate as Settings →
Model tags (`ModelTagStore`, spec #14/#189), exposed over the recall
channel like §2's agent tools. `list_model_tags` already exists (reads
the registry); what's missing is the model side.

- [ ] **8.1 `list_models`** — read side, any authenticated user (same
      posture as `list_model_tags`): the model ids Octave can run — the
      engine catalog for the saved config row (`GET {base_url}/models`,
      the `_engine_raw_models` pattern, best-effort, TLS-verify-off
      stance unchanged) — each with its assigned tags from the
      `model_tags` map, plus the tag registry, `config_saved`, and the
      saved default model. Read-only: **no capability probe** (that
      stays a Settings write-path, spec #189 §3). Engine unreachable →
      still list the tagged models from the stored map, with a sentence
      saying the live catalog was unreachable (recall posture: errors
      are sentences, not exceptions).
- [ ] **8.2 `add_model_tags(model, tags)`** — owner-gated: union the
      tags onto one model's existing set (additive, deliberately unlike
      the REST `PUT /tags/assignments/{model_id}` full-replacement — an
      agent that didn't list first shouldn't clobber tags it can't see).
      Rejects undefined tag names with the valid list in the error
      (REST 422 parity); no saved config row → clear sentence, never
      auto-creates (spec #14 §2). Model ids are declarative — an id not
      in the live catalog is legal (spec #14 posture in `model_tags.py`).
- [ ] **8.3 `remove_model_tags(model, tags)`** — owner-gated: subtract
      the tags from one model's set (empty remainder clears the entry,
      `assign_tags([])` semantics). Removing an unassigned tag or an
      unknown model is an idempotent no-op sentence; undefined tag *names*
      still rejected with the valid list (consistent with 8.2). Tag-*def*
      creation stays Settings-only.
- Bridge parity (the §0 lesson): declare all three tools in
  `octave-recall-bridge.js` TOOLS and add them to the
  `/api/devices/recall` dispatch (or ride §7.1's generalized
  dispatcher if that lands first).
- Acceptance: `list_models` ids match `GET /settings/inference/models`
  (engine up) and degrade cleanly (engine down); a tag added via
  `add_model_tags` is visible in the next `list_models` and in the
  Settings assignments map; undefined tag rejected with the valid list;
  non-owner blocked on 8.2; gate + fresh-context review.

## Related agent-side work (tracked in master TODO.md / uiux, not duplicated here)

- **TODO.md §H** — photo metadata for agents: EXIF extraction on attach +
  compact `[photo: …]` metadata line wired into delivery; geolocation
  permission + per-session privacy gate.
- **uiux §5.1** — LLM settings tool: the *tool* half (allowlisted surface,
  no secrets) lands here conceptually; the review card is uiux §5.3.
- **uiux §6** — "Artifacts & drawing staircase": the UX side of our
  §5 (artifacts) and §6 (display pane).

## Suggested order

2 → 3 → 4 → 5 → 6, with 7.1 folded into whichever branch first adds a second
device-channel tool family. §1 is independent (waits on the C2 runner
settle machinery) and can slot in whenever. §4 splits into sub-branches per
checkbox (store, render, enforce, tools) — it's the biggest piece. §8 is
small and self-contained (two recall-channel tools over existing store code)
— it can slot in right after §2-style patterns are familiar, i.e. any time.
