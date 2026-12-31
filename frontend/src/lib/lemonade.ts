/**
 * Pure attribution + display logic for per-page inference state (§12.1).
 * No React, no fetch — the hook in `usePageInference` feeds it polled data
 * and ContextDock renders the result on the page-context card.
 */

export interface LemonadeSlot {
  id: number;
  state: 'idle' | 'prompt-eval' | 'generating';
  task?: number | null;
  prompt_done: number;
  prompt_total: number;
  gen_decoded: number;
  gen_remain?: number | null;
}

export interface BaselineSlot {
  id: number;
  task: number | null;
  prompt_total: number;
}

/** One relay-logged completion (x_lemonade_context, server-declared). */
export interface CompletionRecord {
  ts: number;
  slot_id: number;
}

export type ResolveResult = { ids: number[]; exact: boolean; shared: boolean };

/** Slots whose work started or grew since the run's idle snapshot. */
export function attributeSlots(
  slots: LemonadeSlot[],
  baseline: Map<number, BaselineSlot>,
): LemonadeSlot[] {
  return slots.filter((s) => {
    const b = baseline.get(s.id);
    if (!b) return s.state !== 'idle' && s.task != null; // new slot appeared mid-run
    if (s.task != null && b.task != null && s.task !== b.task) return true; // new task
    if (s.prompt_total > b.prompt_total) return true; // prompt grew
    return false;
  });
}

/** Among candidates, the chat work: largest prompt. */
export function pickPageSlot(candidates: LemonadeSlot[]): LemonadeSlot | null {
  let best: LemonadeSlot | null = null;
  for (const s of candidates) {
    if (!best || s.prompt_total > best.prompt_total) best = s;
  }
  return best;
}

/**
 * Tier 1 — server-declared attribution. The relay logs every completion
 * with the slot Lemonade assigned it (x_lemonade_context.slot_id).
 * Completions at/after this run's start belong to this page; if the window
 * also touched other slots, say so honestly instead of guessing.
 */
export function resolveMineFromLog(
  completions: CompletionRecord[],
  runStart: number,
): ResolveResult {
  const inWindow = completions
    .filter((c) => c.ts >= runStart)
    .sort((a, b) => a.ts - b.ts);
  if (inWindow.length === 0) return { ids: [], exact: false, shared: false };
  const distinct = [...new Set(inWindow.map((c) => c.slot_id))];
  if (distinct.length === 1) return { ids: distinct, exact: true, shared: false };
  return { ids: distinct, exact: true, shared: true };
}

// --- card display -----------------------------------------------------------

export type CardState = 'idle' | 'processing' | 'generating';
export interface InferenceInfo { state: CardState; detail: string }

/** One poll's counters, kept per slot to compute rates between polls. */
export interface SlotSample { prompt_done: number; gen_decoded: number; ts: number }

const fmtRate = (r: number): string => {
  const v = r >= 100 ? Math.round(r) : Math.round(r * 10) / 10;
  return `${Number.isInteger(v) ? v.toFixed(0) : v} tok/s`;
};

/** "ctx N%" from retained/capacity tokens, or null when unknown. */
export function ctxUsageText(
  retained: number | null | undefined,
  capacity: number | null | undefined,
): string | null {
  if (retained == null || !capacity || capacity <= 0) return null;
  const pct = (retained / capacity) * 100;
  if (pct === 0) return 'ctx 0%';
  if (pct < 1) return 'ctx <1%';
  return `ctx ${Math.round(pct)}%`;
}

/**
 * One slot → the card's state + detail line.
 * idle: context usage of this page's last work (or —)
 * processing: % of prompt evaluated + eval rate
 * generating: generation rate
 */
export function summarizeSlot(
  slot: LemonadeSlot,
  prev: SlotSample | undefined,
  now: number,
  ctxText: string | null,
): InferenceInfo {
  const dt = prev ? (now - prev.ts) / 1000 : 0;

  if (slot.state === 'prompt-eval') {
    const pct = slot.prompt_total > 0
      ? Math.round((slot.prompt_done / slot.prompt_total) * 100)
      : 0;
    const rate = dt > 0 && prev ? (slot.prompt_done - prev.prompt_done) / dt : null;
    const detail = rate != null ? `${pct}% · ${fmtRate(rate)}` : `${pct}%`;
    return { state: 'processing', detail };
  }

  if (slot.state === 'generating') {
    const rate = dt > 0 && prev ? (slot.gen_decoded - prev.gen_decoded) / dt : null;
    return {
      state: 'generating',
      detail: rate != null ? fmtRate(rate) : 'starting…',
    };
  }

  return { state: 'idle', detail: ctxText ?? '—' };
}
