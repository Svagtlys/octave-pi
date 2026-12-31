# Octave Pi — UI/UX To-Do (collated 2027-01-08)

> Working checklist distilled from `TODO.md`, `README.md` (Roadmap),
> `docs/plans/mobile-ux-decision.md` (D4 "Quiet Room" is the canonical
> mobile design; D2 "Reading Room" + extended D4 for desktop), open
> `area:ui` GitHub issues, and memory notes. Canonical roadmaps stay in
> README/TODO — this file is the **front-end-experience** view of them,
> mobile-first with desktop refinements after.

## 0. Recently shipped (context, not to-do)

- Drawer tab **pull gesture**: drag the edge tab and the drawer follows the
  finger in real time, snapping open/closed on release — past the midpoint,
  or by flick if fast; taps under slop still toggle (keyboard/AT intact).
  Both drawers share `useDrawerPull` (2026-12-29, develop f327c9d).
- “↑ top” refined: jumps to the start of the **message being read** (row at
  the viewport centre line), not the top of the loaded chat — so a long LLM
  reply can be re-read from its first line (2026-12-29, develop bd9b4fe).
- One-finger scroll fixed: session pages no longer hijack phone scroll
  (2027-01-08). Watch for regressions in the sticky-composer /
  in-page-scroll pair.
- Page delete affordance: ToC row ⋯ → 🗑 + notebook hover 🗑 (2027-01-06).
- Dark-mode foundation: `[data-theme=dark]` tokens, `theme.ts` controller,
  no-FOUC boot, Settings Appearance card, SpineNav ThemeToggle (2026-12-24).
- Focus mode: manual `f` / masthead chip + `set_focus_mode` model tool
  (verified 2026-12-24), persisted, ~500 ms fold.
- Ledger v1: files + tool calls + touched/deleted files, Sections/Timeline
  modes, provenance jump, attachment backlinks (↳N).
- Voice: STT input (🎙 → editable text) and TTS read-aloud core
  (per-message 🔊, auto-read Off/last, voice picker).
- LLM agent creation direct-create v1 (owner-gated recall-channel tools).
- §1.1 page soft-delete + undo — verified already in tree on develop
  (tombstone `deleted_at`, `purge_deleted` sweep, `POST /restore` endpoint,
  owner-only + live-session 409, frontend undo snackbar). No new work.
- §1.2 "This page" sheet — header collapses to title + ⋯ at ≤640 px; one
  sheet hosts pin / style / persona / focus (feature/chat-settings-modal,
  5 component tests).
- Pinned-bar readability in dark mode: SideRail .tab/.sticky now carry explicit var(--color-text) - buttons do not inherit color, so dark mode painted browser-default ink on the dark panel (Momo screenshot, 2026-12-30). SpineNav brand anchored above the scroll body; page lists expand per-notebook on hover; settings row moved to Appendix.
- Ribbon/pinned chips: stable per-page colors, creation-order sort, no-op on identical refetches (kills the stream-start flash), +5 contract tests.
- Ledger v1.5: live updates while the page runs (poll + settle on idle); sections mode groups activity by tool with counts; touched files render as a collapsible directory tree (folders first, leaves keep jump links).

## 1. Mobile UX (top priority)

- [x] **1.1 Page-delete rework** — verified already shipped on develop:
      cramped + unintuitive on mobile; redesign *across* surfaces (ToC +
      chat), not a spot-fix (TODO §G). Decision recorded: **soft-delete
      first** (`status='deleted'` + purge sweep) so the ~8 s undo snackbar
      is honest, hard purge later. Verify FK cascade (margin notes, pins →
      ribbon drop, stickies) and add tests: owner-only, hidden from
      list/endpoints, undo restores within window. **DONE** — tombstone +
      purge sweep + restore endpoint + undo snackbar all in tree; see §0.
- [x] **1.2 "This chat" settings modal** — consolidated the crowded chat
      header (persona / style / pin, arguably focus-mode) behind one gear/⋯
      on small screens; persona must never overflow; focus affordance needs
      a home that doesn't fight the composer. **DONE (feature/chat-settings-modal):**
      ≤640 px → title + ⋯ only; the "This page" sheet holds pin, style,
      persona and focus mode; desktop keeps the inline controls.
- [ ] **1.3 Verify stopgaps on a real phone** — (a) header persona wraps
      cleanly, (b) focus chip clears Send even while the composer grows.
      If (b) fails, 1.2 is the fix, not another raise/wrap patch.
- [ ] **1.4 Live-session delete guard** — deleting the page you're in →
      land on the parent notebook ToC; deleting a *running* session →
      friendly "stop it first" (offer abort-then-delete) instead of a raw 409.
- [ ] **1.5 Touch affordances** — ⋯/✎ and similar hover-reveal controls need
      reliable tap targets on touch (pairs with 2.3; same code, two modes).
- [ ] **1.6 Image history in reopened transcripts** — pi stores image bytes
      in the session file but ingest replays text only, so reopened pages
      show no thumbnails (TODO §Chat #2). Thread image blocks through
      `pi_bridge/ingest` + the transcript endpoint (or per-message image URL).
- [x] **1.7 Drawer dismiss via the side pull-out** — on mobile the side
      pullouts (page-context dock + margin notes) must keep their dismiss
      reachable; the ✕ inside the panel header was not enough — the *edge
      pull-out itself* should stay visible and double as the toggle
      (reported on the phone, twice). **DONE:** the "margin" / "page" edge
      tabs now render above the open drawer (z 70 > panel z 60) and toggle
      it open↔closed with an Open/Close label; pinned header + ✕ kept as a
      secondary affordance. 2 AppShell toggle tests.
- [x] **1.8 Re-open at newest + “↑ top” button** — re-opening a tab (phone,
      bfcache, SPA remount) used to land wherever the browser left the
      scroller; it should open on the newest message, and there should be a
      bottom-reachable “top of transcript” button so you never scroll up
      long messages by hand. **DONE (ui/reopen-scroll-top):** ready/remount
      snap-to-bottom while following, re-pin on tab visibility/focus, and a
      pill cluster above the composer — “↑ top” always while reading history,
      “↓ latest” when content arrives; 3 new view tests.
- [x] **1.9 Mobile overflow bug** — on mobile, long messages overflow past
      the right edge of the screen (reported on the phone). Root cause:
      `overflow-wrap` on the `.content` wrapper does not inherit, so it never
      reached the agent markdown blocks — a long unbroken token (URL, code,
      path) in `.md p/code/li/td/th` spilled the column and turned the
      transcript into a horizontal scroller; wide tables did the same. **DONE
      (ui/mobile-overflow-wrap):** every md block gets `overflow-wrap:
      anywhere` (pre keeps its own overflow-x scroll so code lines scroll
      rather than wrap), wide tables scroll in place, thinking blocks wrap.
      *(Note: this item + 1.10 were dropped from the doc by a merge on
      2026-12-29 — restored here so they can't be lost again.)*
- [x] **1.10 Drawer movement** — chat side pull-outs (page-context dock,
      margin notes) covered ~55% of a phone screen with no way to move them
      while open. **DONE (ui/drawer-resize):** the drawer is now *movable in
      width* — drag its inner edge to squeeze/widen (`overflow-wrap`-safe,
      clamped 160 px–90 vw), arrow keys nudge it (arrow points where the
      handle moves), double-tap resets; width persists per device;
      docked desktop layout untouched. A true free-drag reposition is still
      possible later if squeezing proves not enough.
- [x] **1.11 Drawer tabs ride the drawers** — the edge pull-out tabs used to
      sit *on top of* the open drawer's content (z 70 overlay, §1.7's fix);
      Momo 2026-12-29: “the tabs should slide across the screen together
      with the drawers”. **DONE (ui/drawer-tab-slide → develop 6b8cd8d):**
      each drawer + its tab is now one sliding unit rendered by the panel —
      closed, the tab lands exactly at the screen edge; open, it rides the
      drawer's leading edge and never covers content. Width-resize stays
      exact (percentage translate), focus mode still hides tab + drawer.
      Tabs keep toggle semantics; accessible names gain “drawer” to stay
      distinct from the panels' own close buttons.
- [x] **1.12 Composer overflow on mobile** — long unbroken tokens in the
      input box (and the `!tool` autocomplete option names) still pushed
      past the viewport after the §1.9 transcript fix, because the textarea
      and dropdown options had no wrap rule of their own. **DONE (develop
      8c26177):** `overflow-wrap: anywhere` on `.textarea`, `.optionName`
      and `.optionDescription` — tokens break inside the box instead of
      spilling the layout.
- [x] **1.13 Focus pill crowds the composer on mobile** — the floating
      focus-mode chip sat in the composer area on phones (Momo 2026-12-29).
      **DONE (develop 8c26177):** idle chip hidden ≤640 px (focus stays
      reachable from the This-page sheet); while focus mode IS on the pill
      remains — it is the only at-a-glance exit, since Esc/f are
      keyboard-only.
- [x] **1.14 Message text sits too far right on mobile** — the 34 px avatar
      column + row side padding pushed message text ~60 px from the left
      edge on phones (Momo 2026-12-29). **DONE (develop 8c26177):**
      decorative avatar hidden ≤640 px (author name + role badge in the
      header row already identify the speaker) and row side-padding zeroed —
      text now runs to the transcript edge.
- [x] **1.15 Address bar stays open, hides Send** — on the phone the mobile
      browser kept its address bar expanded while on Octave (Momo 2026-12-29),
      hiding the composer/Send. Root cause: Chrome Android + iOS Safari only
      auto-hide their toolbar when the **document** scrolls; our fixed 100dvh
      shell scrolls an inner `.scrollRegion`, so the root never moves (and
      dvh stays “large”, pushing the composer under the bar). **DONE (develop
      develop, “mirror the transcript onto document scroll”):** on phones (≤767 px, where `--ui-zoom` is 1) the chat view
      grows `<body>` to the transcript height and mirrors its scrollTop onto
      window scroll — document scroll now tracks reading position, triggering
      native toolbar hide/restore; `.desk` becomes `position:fixed`
      on mobile so it stays put while the document moves behind it.
      One-finger inner scroller untouched;
      ≥768 px (zoomed tablets/desktop) stays on the fixed shell until
      real-device verification. 3 unit tests + headless mobile pattern test.

## 2. Desktop layout (TODO "UI — Desktop layout")

- [ ] **2.1** ≥1024 px: ToC as a persistent narrow left column (notebook
      heads) beside the current page — navigation stays the book.
- [ ] **2.2** Transcript two-column friendly: generous measure, readable
      line length; composer not pinned to a phone-width column.
- [ ] **2.3** Hover affordances for touch-origin controls + keyboard
      shortcuts: `n` new page, `/` focus composer, `⌘K` ToC.
- [x] **2.4** Ribbon rail (pinned pages) on the right edge at desktop
      widths instead of the mobile fold - DONE: SideRail (D5) docks pinned pages
      + Now in a right column at >=1460px, replacing the floating RibbonRail.
- [ ] **2.5** Breakpoint audit: Settings/Appendix tables currently stack
      like phone cards on wide screens — give them real table layouts.
- [ ] **2.6 BUG — pinned tabs flash on mobile while the LLM streams** (Momo
      2026-12-31): each new line from the model makes the pinned page tabs
      flicker/flash on phone widths. The ribbon-chip stream-start flash was
      fixed by stable keys + no-op refetches (§Done note, ribbon chips), but
      the mobile pinned tab bar still re-renders per streamed change — find
      what invalidates it (likely a parent re-render or key/order churn on
      each message update) and isolate the tabs from streaming state.
- [ ] **2.7 Drag-to-reorder pinned items** (Momo 2026-12-31): drag pinned
      pages to reorder — tabs on mobile, cards on desktop. Today order is
      creation-order sort; persist the user's manual order per-user (a pin
      row field or user pref), keep creation order as the default for new
      pins, and make drops atomic (order updates once on release, not per
      pixel).

## 3. Ledger & provenance v2 (TODO §Ledger)

- [ ] **3.1 Full backlinks** — "which responses later referenced this
      file": scan assistant content for file refs → multiple seqs per row.
- [ ] **3.2 Tool-call status badge** (ok/error) — needs pairing
      `tool_call` ↔ `tool_result.is_error`.
- [ ] **3.3 Snapshot/view created & touched files** — clicking a `touched`
      row today only jumps; add sandboxed content view (realpath-containment
      inside the session's pi-home, viewable-mime + size caps). NOT a raw
      read-from-args endpoint.
- [ ] **3.4 Draw on ledger items** — freehand ink / arrows / rectangles;
      strokes persist as first-class ledger annotations (not flattened
      pixels) and flow back into the model's context as image + annotation
      set.
- **3.5 Turn structure: stop merging a turn into one blob** (Momo
      2026-12-30). Today `persist.py` writes ALL of an agent turn's text
      as ONE `assistant_message` at `agent_settled`, and the tool calls in
      between render as small collapsed pills — so a multi-tool turn reads
      as one long run-on monologue. Two halves:
  - **a. data — MOVED 2026-12-31** → TODO.md "Backend follow-ups" (branch
    `docs/backend-items-out-of-uiux`): persist each assistant text segment
    as its own row, interleaved with `tool_call`/`tool_result` rows in seq
    order; old sessions keep their single blob so the renderer must handle
    both shapes. Split agreed via handoff note to the UI session (sent
    2026-12-31): UI keeps (b), backend takes (a) + §10.5 events.
  - [ ] **b. UI** — render a turn as an ordered block sequence: segment →
    visible tool card (name + status badge, expandable args/output) → next
    segment → … → final segment, so the model's work is legible instead of
    hidden in a wall of text; must handle both data shapes (old blob vs new
    segmented rows). Supersedes/absorbs 10.6 (unpaired rows) and 3.2 (status
    badges); depends on 10.5 (events exposed with pairing fields).

## 4. Voice I/O (TODO §Voice, roadmap #11)

- [ ] **4.1 TTS polish** — sentence-chunk streaming (voice starts before
      the reply finishes); "all" auto-read mode; per-user voice pref on the
      user row (follows account across devices) instead of localStorage.
- [ ] **4.2 Full voice loop** — continuous capture (VAD or hold-to-talk v1,
      not click-per-utterance) → page router (embedding match + LLM
      pick-or-create, names its page out loud) → contract pass (≤2
      clarifying rounds) → send → speak reply. Mood tag on the *human*
      input (`[mood: …]` as context, never raw transcript text), may steer
      prosody. UI: floating mic orb (listening/thinking/speaking) with
      barge-in; v1 push-to-talk.

## 5. Model control & review cards (roadmap #9–10, TODO §I)

- [ ] **5.1 LLM settings tool** — narrow allowlisted settings surface
      (default model, focus mode, inference params); every write surfaces a
      settings-change card (before→after + one-click undo); never exposes
      secrets/vault.
- [ ] **5.2 Agent-edit propose → diff card → approve** — `get` free,
      `patch` PROPOSED only; approval IS the command record; no silent
      writes; owner-scope + tag-registry validation (existing 422 path).
      (Direct-create v1 shipped; the diff-card refinement is the open part.)
- [ ] **5.3 Shared review-card seam** — one card component reused by 5.1/5.2
      so before→after, apply/reject, undo stay consistent.

## 6. Artifacts & drawing staircase (roadmap #5–#8)

- [ ] **6.1 LLM web-page artifacts** — ` ```artifact ` fence → store →
      sandboxed iframe viewer route; versioned per turn; openable as
      notebook pages.
- [ ] **6.2 Sketchpad composer attachment** — blank-canvas sheet: draw,
      optionally hand/lasso-edit, attach to the next prompt as an image part.
- [ ] **6.3 Ink on artifacts** — pick route after 6.1/6.2 prototype:
      (a) overlay ink over live iframe, (b) one-click screenshot → drawable
      ledger image (simpler, survives re-renders).

## 7. Cross-page conversations @pagename — UI surface (TODO §E)

> Substrate, `octave-pages` tool, and safety/liveness moved to
> `docs/agent-tools-to-do.md` §1. This section is what the user sees.

- [ ] **7.1** `@` autocomplete in ChatInput (page titles, owner-resolvable
      pages only), mirroring the existing slash-command affordance.
- [ ] **7.2** Incoming page messages render distinctly — source chip linking
      to the originating page (like margin pins); per-session inbox counter
      in the This-page card.

## 8. Providers & subscriptions UI (roadmap #1)

- [ ] **8.1 Claude Pro/Max/Ultra via `pi-claude-pro`** — experimental,
      off-by-default toggle + Appendix login-paste flow; usage footers
      visible in transcript. Integration sketch in
      `plans/subscription-providers.md`.
- [ ] **8.2 ChatGPT/Codex/Copilot** — pi-native `/login` flows through the
      same Appendix login-paste surface (see support matrix in the plan).

## 9. Dark-mode follow-ups (TODO §Voice/Dark mode)

- **9.1** Persist theme on the **user row** (like voice prefs) so it follows
      the account across devices — tracked in TODO.md "Dark mode" section
      ("Persist the mode on the user row"); no separate UI work beyond the
      existing Settings Appearance card. Pointer kept here 2026-12-31.
- [ ] **9.2** Verify ledger thumbnails + PDF frames don't double-flip under
      `[data-theme=dark]`; add `--color-ribbon-*` tokens and tokenize
      `RibbonRail` module CSS (only remaining hex literals).

## 10. Migrated from GitHub issues (issues closed 2027-01-08)

These were open `area:ui` issues; the checklist line is now the tracker.

- [ ] **10.1 MCP tool explorer + manual invocation UI** (was #50) — server
      CRUD exists (`/mcp`); the tool-level browser with schemas and a manual
      invoke path does not (explicitly absent per `McpServersView`).
- [ ] **10.2 Context vault browser at `/vault`** (was #51) — categorized
      skills / prompts / preferences; the route is currently a
      PlaceholderView pointing at these issues.
- [ ] **10.3 Vault item editor** (was #52) — create/edit/delete vault items.
- [ ] **10.4 Per-session context viewer** (was #53) — what is injected into a
      running session (agent definition, persona, context items), viewable
      from the page or Appendix.
- **10.5 Expose `tool_call`/`tool_result` events in the transcript API**
      (was #158) — **MOVED 2026-12-31** → TODO.md "Backend follow-ups"
      (branch `docs/backend-items-out-of-uiux`). Dependency of §3.2 status
      badges + §3.5 renderer.
- [ ] **10.5 UI half** — once events are exposed: transcript/ledger renders
      tool cards from them (name + status badge, expandable args/output,
      pairing-aware); no nameless 'tool' error cards (see 10.6).
- [ ] **10.6 Bug: unpaired tool-call rows render nameless 'tool' error
      cards** (was #195).

Closed as superseded (no checklist line needed):

- **#54 agent status dashboard** — session state is visible in the notebook
  UI (ToC running badges, This-page card); agent definitions live at `/agents`.
- **#55 agent panel in chat** — replaced by the This-page card + agent editor
  + ledger.
- **#59 user preferences panel** — Settings has Theme / model assignment /
      MCP / devices cards; residual gaps (voice pref persistence, language)
      are §4.1/§9.1.
- **#119 responsive mobile shell** — superseded by the E³ notebook UI
  (mobile-first) + 2027-01-08 scroll fix; live follow-ups are §1–§2.

## 11. Parked (README "Still parked" + later buckets)

- Charts for structured tool output (needs an output schema to honor).
- Runners settings UI.
- Bulk tidy: multi-select in notebook view ("delete these 12 old pages").
- Full voice mode wake-word (v1 is push-to-talk).

## 12. Queued from the phone (2026-12-29)

- [x] **12.1 Lemonade slot stats** — shipped on develop: `routes/lemonade.py`
      `GET /slots` proxy (e744400), live slot stats in the This-page card
      (043cff5, 5ed0702 this-page-only), exact session→slot via
      `x_lemonade_context` + `/api/llm` proxy join table (b47fdf8) — phase-2
      attribution done, heuristic retired. ⚠ open: `fix/llm-proxy-import`
      (import regression). Logged done 2026-12-31 by backend session.
- [ ] **12.2 Ctrl/Cmd+click nav items → new tab** — SpineNav / ToC links are
      SPA navigations; a Ctrl/⌘-click should open that route in a new browser
      tab like a real link (intercept only when the modifier is held).
- [ ] **12.3 Browser tab title from the open page** — `document.title`
      should track the active notebook/page (e.g. “Page · Notebook — Octave")
      so multiple tabs and history are distinguishable. Pairs with 12.5.
- [ ] **12.4 Notebooks: allow deleting** — pages have soft-delete + undo
      (1.1); notebooks have no delete path. UI affordance mirrors §1.1: ToC /
      notebook-row 🗑 + "Delete notebook?" confirm + undo snackbar. Backend
      half (soft-delete + restore, owner-only, contained pages/shelves check,
      live-session guard) **MOVED 2026-12-31** → TODO.md "Backend follow-ups"
      (branch `docs/backend-items-out-of-uiux`) — one unit with this UI line.
- [ ] **12.5 Agent done / paused indicators** — when a session's agent
      finishes a turn, pauses, or is waiting on something: an audio cue
      (subtle chime, user-toggleable), a browser-tab indicator (title badge,
      pairs with 12.3), and an in-page indicator (status dot on the ToC row /
      state card). Same treatment for other end states (error, needs input).

## Suggested order (mobile-first)

1. **§1 mobile** — 1.1 ✅ + 1.2 ✅ (both done this pass); next: 1.3 (phone
   verify of header/focus stopgaps), 1.4 (live guard UX), 1.5 (touch
   affordances), 1.6 (image history).
2. **§9 dark-mode follow-ups** (small, closes the Dec-24 work).
3. **§10.6 tool-card bug** + **§10.5 transcript API events** (small,
   unblock §3.2).
4. **§2 desktop layout** (D2 + extended D4) — after mobile is stable.
5. **§12 queued phone items** — 12.1 Lemonade stats (needs the new proxy
   endpoint), 12.2–12.3 small browser-ergonomics pair, 12.4 notebook delete,
   12.5 done/paused indicators.
5. **§3 ledger v2** then **§6 artifacts/ink staircase** (viewer → ink →
   sketchpad order, per README).
6. **§5 review-card seam** before anything else that writes settings.
7. **§10.1–10.4 MCP/vault/context surfaces**, **§7 @page UI surface**
   (with agent-tools §1 substrate+tool), **§8 providers**, **§4 voice loop**
   — independent tracks.
