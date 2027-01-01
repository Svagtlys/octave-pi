# Handoff — feature/model-discovery-tagging (agent-tools §8)

**From:** Code Manager · **For:** Octave Coder · **Date:** 2027-01-01
**Spec:** `docs/agent-tools-to-do.md` §8 (Model discovery & tagging,
direction 2027-01-01; Momo approved additive semantics + `remove_model_tags`).
**Branch:** `feature/model-discovery-tagging` off `develop`.
**Review:** Code Manager, fresh context, findings →
`docs/reviews/feature-model-discovery-tagging.md`.

## What

Three new recall-channel tools so an agent can see the models Octave runs
and manage their capability tags:

1. `list_models` — read side, any authenticated user.
2. `add_model_tags(model, tags)` — owner-gated, **additive** union.
3. `remove_model_tags(model, tags)` — owner-gated, subtract; empty
   remainder clears the entry.

All over the existing substrate — no new DB objects, no new REST routes.

## Where (all in `backend/`)

| File | Change |
|---|---|
| `src/octave/recall/server.py` | the three `@mcp.tool()` functions |
| `src/octave/recall/assets/octave-recall-bridge.js` | TOOLS entries (name, description, inputSchema) |
| `src/octave/routes/devices.py` | add the three to the `/devices/recall` dispatch dict |
| `tests/test_recall_agent_tools.py` | tests (follow its existing fixtures/patterns) |

## Patterns to copy (read these first)

- **Tool shape:** `list_agents` / `create_agent` / `list_model_tags` in
  `recall/server.py` — `@mcp.tool()`, async, plain-text return, errors are
  sentences via `_fail(...)` (never exceptions), `_ctx()` for the session
  factory, `ctx["owner"]` for the acting user.
- **Owner gate:** `create_agent`'s `user.role != UserRole.OWNER` check →
  fail sentence. Apply to 8.2/8.3; 8.1 stays any-authenticated like
  `list_model_tags`.
- **Tag store:** `octave/db/model_tags.py` — `ModelTagStore.tags_for`,
  `assign_tags` (full replacement; `[]` clears), `list_tag_defs`,
  `models_by_tag`. Additive add = `assign_tags(tags=sorted(existing ∪ new))`;
  remove = `assign_tags(tags=sorted(existing − requested))` (empty list
  clears the entry). `ModelTagUndefined` / `ModelTagConfigMissing` are the
  error cases to catch and turn into sentences (list the valid tag names in
  the undefined-tags sentence, same as `create_agent`).
- **Engine catalog fetch:** `_engine_raw_models` in
  `routes/settings_inference.py` — `httpx` GET `{base_url}/models`, bearer
  `api_key` if set, `verify=False` unless `OCTAVE_ENGINE_VERIFY_TLS=1`,
  10 s timeout. Read the saved config row via
  `InferenceConfigStore`/`InferenceConfig` (`SINGLETON_ID` = `"default"`).
  In the recall server make the fetch a small module-level helper so tests
  can monkeypatch it — no live engine in CI.
- **Bridge + dispatch:** the `TOOLS` array in
  `recall/assets/octave-recall-bridge.js` and the `fn = {…}.get(body.tool)`
  dict in `routes/devices.py` — every recall tool appears in both
  (the §0 bridge-gap lesson).

## Semantics (normative)

**`list_models`** — output, in this order:
1. Models Octave can run: engine catalog entries (id, provider, input
   modalities, engine labels if reported), each with its assigned tags from
   the `model_tags` map; mark the saved `default_model`.
2. The tag registry (`name: description`) and `config_saved` state.
3. Degrades: engine unreachable → still list the tagged models from the
   stored map + one sentence saying the live catalog was unreachable.
   No saved config row → one sentence (no engine configured), no
   auto-creation. **No capability probe** — read-only (spec #189 §3).

**`add_model_tags(model, tags)`** — owner-gated. Union onto the model's
existing tags (an agent that didn't list first must not clobber). Undefined
tag names → sentence listing the valid ones. No saved config row → sentence,
never auto-create (spec #14 §2). Model ids are declarative: an id absent
from the live catalog is still legal — do not 404 it. Commit after the
write (recall tools own their commit, cf. `create_agent`).

**`remove_model_tags(model, tags)`** — owner-gated. Subtract; empty
remainder clears the entry. Removing an unassigned tag or an unknown model
= idempotent no-op sentence. Undefined tag *names* still rejected with the
valid list.

## Tests (gate must be green)

- `list_models`: tags joined to catalog entries; engine-down degradation
  (monkeypatch the fetch helper to raise); no-config sentence.
- `add_model_tags`: union keeps existing tags; undefined tag → sentence
  with valid list; member (non-owner) blocked; owner succeeds.
- `remove_model_tags`: subtract; clear-to-empty; no-op cases; non-owner
  blocked.
- Bridge/dispatch: the three tools present in the bridge `TOOLS` array and
  the devices dispatch dict (string-level test is fine — the point is they
  are declared, per §0).

## Process

1. Worktree off `develop`, branch `feature/model-discovery-tagging`.
2. `scripts/ship.sh` green (backend pytest + vitest + tsc/vite).
3. Report back to Code Manager (session + `send_agent_message`) with:
   branch, worktree path, gate output, and a one-paragraph summary of the
   diff. Code Manager runs the fresh-context review; do **not** merge —
   ship step is the manager's.
4. No scope beyond §8: no new REST routes, no new tables, no tag-def
   creation tool, no UI.
