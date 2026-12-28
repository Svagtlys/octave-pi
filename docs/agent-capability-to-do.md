# Octave Pi — Agent-Capability To-Do (collated 2026-12-28)

> Working checklist for the **agent-facing tool surface**: what agents can
> read, write and configure about agents, skills, MCP tools, artifacts.
> Parallel to `docs/uiux-to-do.md` (which owns the front-end experience;
> its §6 "Artifacts & drawing staircase" is the UX side of our §4–5).
> Source: Momo's 2026-12-28 direction — (1) CRUD tools for MCP servers,
> skills and agents via recall channel; (2) tool aliases + tool tags that
> gate per-agent access; (3) artifacts as a display surface.
>
> Process: one checkbox per branch where possible (`docs/WORKFLOW.md`);
> owner-gating is a hard requirement on every write/delete item below —
> those sit in Momo's mandatory spot-check list, not just the gate.

## 0. Recently shipped (context, not to-do)

- LLM agent creation v1: `list_agents`, `list_model_tags`, `create_agent`
  owner-gated on the recall channel (`feature/llm-create-agent`).
- MCP server config persistence: settings store + `POST/GET /api/mcp-servers`,
  rendered into the pi home `mcp.json` (#144).
- Device recall channel: pairing → bundle → `octave-recall-bridge.js`
  stdio MCP server → `POST /api/devices/recall`.
- pi native MCP surface (verified in pi-mcp/pi-coding-agent dist):
  per-server `exposure`, per-tool `toolExposure` (`direct|codemode|deferred|hidden`),
  server entry key = model-facing namespace (with aliases), extension
  re-registration of tools, `prepareLoadout` hook. Our §3 builds on this.

## 1. Agent editing tools

- [ ] **1.1 `update_agent`** — rename a field set: `prompt`, `model_tags`.
      Upsert under the existing name (never changes identity); rejects
      unknown tags with the valid list in the error. Owner-gated.
- [ ] **1.2 `delete_agent`** — with confirm round-trip before the write.
      Error when the agent doesn't exist; no cascade surprises (check what
      references AgentDefinition: assignments, sessions).
- Acceptance: parity with REST agent routes; tests for non-owner blocked,
  bad tag rejected, timestamps preserved on update.

## 2. Skill CRUD (vault items, kind=skill)

- [ ] **2.1 `list_skills` / `get_skill`** — name + description summary, then
      full body.
- [ ] **2.2 `save_skill(name, description, body)`** — SKILL.md-style
      content; upsert under name; renders into the pi home skills dir like
      `render_skill_file` does today (same path, so no new render code).
- [ ] **2.3 `delete_skill`** — confirm round-trip.
- Acceptance: saved skill appears in a fresh pi session's available-skills
  list; agent assignment by tags still works after save.

## 3. Tool naming & per-agent access (aliases + tags)

Goal: `mcpjungle_trilium_get_note_content` → short alias, and agents only
see tools their tags allow. Build on pi's native surface (§0), not a proxy.

- [ ] **3.1 Policy store** — table `tool_policy {server, tool, alias?,
      tags[], exposure?}` + owner-gated REST CRUD (`/api/mcp-tools/policies`).
      Mirrors how pi persists per-tool `toolExposure` in `mcp.json`.
- [ ] **3.2 Render** — `pihome.py` emits native `toolExposure` plus app-level
      `toolAliases` / `toolTags` into each `mcp.json` entry (pi's trust
      boundary keeps unknown app fields; verified in config-schema docs).
- [ ] **3.3 Enforce** — rendered extension `octave-tool-policy.ts`: after MCP
      connect, re-register aliased tools under the short name (hide original,
      same pattern pi's own mcp extension uses for demoted tools); filter the
      per-session loadout by tag intersection with the session agent's tags
      (agent identity + tags rendered into the home at spawn). Default:
      untagged tools visible to all agents; strict mode opt-in later.
- [ ] **3.4 Agent-side tools** — `list_tool_policies`,
      `set_tool_policy(server, tool, {alias?, tags?, exposure?})`,
      `clear_tool_policy(...)`, owner-gated; note that changes apply at next
      session spawn (bundle re-render), not mid-session.
- [ ] **3.5 Optional** — default large gateway servers to `deferred` +
      `tool_search` so big tool surfaces stay callable without being declared.
- Acceptance: transcript shows the alias; tagged agent cannot call a
  disallowed tool (call fails with a clear error); non-owner blocked;
  gate + fresh-context review.

## 4. Artifacts (new object, CRUD)

- [ ] **4.1 Model** — `Artifact {id, user_id, title, html_body, visibility
      ('private'|'unlisted'), created_at, updated_at}` + migration.
- [ ] **4.2 REST** — `GET/POST /api/artifacts`, `GET/PUT/DELETE
      /api/artifacts/{id}`; owner-gated; size cap on `html_body` (~1 MiB);
      tests incl. FK cascade and non-owner 403/404 (match vault behavior).
- [ ] **4.3 Agent tools** — `create_artifact(title, html)`, `get_artifact`,
      `update_artifact`, `delete_artifact` (+confirm), via recall channel.
- Acceptance: full CRUD round-trip in tests; a created artifact is fetchable
  by id and shows in the UI list once §5 lands.

## 5. Artifact display (chat → artifact pane)

- [ ] **5.1 `show_artifact(artifact_id, mode)`** — event to frontend: chat
      pane replaced by sandboxed iframe (`sandbox="allow-scripts"`, no
      storage unless needed); collapsible mini-chat rail stays for
      follow-up/debug.
- [ ] **5.2 Restore + deep link** — back affordance returns to the session;
      `/artifact/{id}` opens it standalone (unlisted visibility gates this).
- Acceptance: E2E leg runs (sessions + storage touched); script-heavy
  artifact stays sandboxed (no localStorage/cookies leakage); mobile-first
  layout per uiux doc conventions.

## 6. Platform hygiene

- [ ] **6.1 Generalize device dispatcher** — `POST /api/devices/recall` →
      `POST /api/devices/tool` with an explicit tool allowlist (recall +
      agent + skill + tool-policy + artifact tools); keep `/recall` as a
      thin alias one release for the bridge's current code.
- [ ] **6.2 Sync develop ← pi-runtime** — local/origin `develop` is 202
      commits behind `pi-runtime`; the new workflow assumes develop is the
      integration point, so either merge forward (needs Momo's OK, it's a
      remote-affecting move) or re-point the workflow's base branch.

## Suggested order

1 → 2 → 3 → 4 → 5, with 6.1 folded into whichever branch first adds a
second device-channel tool family and 6.2 done before the first ship on a
develop-based worktree. §3 splits into sub-branches per checkbox (store,
render, enforce, tools) — it's the biggest piece.
