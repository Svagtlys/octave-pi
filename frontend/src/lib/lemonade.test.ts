import { describe, expect, it } from 'vitest';
import {
  attributeSlots,
  ctxUsageText,
  pickPageSlot,
  resolveMineFromLog,
  summarizeSlot,
  type BaselineSlot,
  type LemonadeSlot,
} from './lemonade';

const slot = (over: Partial<LemonadeSlot>): LemonadeSlot => ({
  id: 0,
  state: 'idle',
  task: null,
  prompt_done: 0,
  prompt_total: 0,
  gen_decoded: 0,
  ...over,
});

const base = (id: number, over?: Partial<BaselineSlot>): Map<number, BaselineSlot> =>
  new Map([[id, { id, task: 100, prompt_total: 50, ...over }]]);

describe('resolveMineFromLog (§12.1 tier 1 — exact, x_lemonade_context)', () => {
  const runStart = 1000;
  it('falls back when the relay saw no completions this run', () => {
    expect(resolveMineFromLog([], runStart)).toEqual({
      ids: [], exact: false, shared: false,
    });
  });
  it('ignores completions from before the run started', () => {
    expect(
      resolveMineFromLog([{ ts: 999, slot_id: 2 }], runStart),
    ).toEqual({ ids: [], exact: false, shared: false });
  });
  it('attributes the single slot that served this run', () => {
    expect(
      resolveMineFromLog([
        { ts: 1001, slot_id: 2 },
        { ts: 1005, slot_id: 2 },
      ], runStart),
    ).toEqual({ ids: [2], exact: true, shared: false });
  });
  it('flags concurrent runs honestly when the window touched two slots', () => {
    const r = resolveMineFromLog([
      { ts: 1001, slot_id: 2 },
      { ts: 1002, slot_id: 3 },
    ], runStart);
    expect(r.exact).toBe(true);
    expect(r.shared).toBe(true);
    expect([...r.ids].sort()).toEqual([2, 3]);
  });
});

describe('attributeSlots (§12.1 tier 2 — heuristic baseline)', () => {
  it('flags a slot that picked up a new task during the run', () => {
    const b = base(0, { task: 100 });
    expect(attributeSlots([slot({ id: 0, task: 101 })], b)).toHaveLength(1);
  });
  it('flags a slot whose prompt grew', () => {
    const b = base(0);
    expect(attributeSlots([slot({ id: 0, prompt_total: 900 })], b)).toHaveLength(1);
  });
  it('ignores slots unchanged since the baseline', () => {
    const b = base(0);
    expect(
      attributeSlots([slot({ id: 0, task: 100, prompt_total: 50 })], b),
    ).toHaveLength(0);
  });
});

describe('pickPageSlot (§12.1 — chat work wins)', () => {
  it('picks the largest prompt among candidates', () => {
    const pick = pickPageSlot([
      slot({ id: 0, prompt_total: 95 }),
      slot({ id: 1, prompt_total: 842 }),
    ]);
    expect(pick?.id).toBe(1);
  });
  it('returns null with no candidates', () => {
    expect(pickPageSlot([])).toBeNull();
  });
});

describe('ctxUsageText (idle detail line)', () => {
  it('computes the percentage of retained context', () => {
    expect(ctxUsageText(32768, 65536)).toBe('ctx 50%');
  });
  it('shows sub-1% honestly', () => {
    expect(ctxUsageText(72, 65536)).toBe('ctx <1%');
    expect(ctxUsageText(0, 65536)).toBe('ctx 0%');
  });
  it('is null when capacity is unknown', () => {
    expect(ctxUsageText(72, null)).toBeNull();
    expect(ctxUsageText(null, 65536)).toBeNull();
  });
});

describe('summarizeSlot (state + detail line)', () => {
  const now = 2_000_000;
  it('idle shows context usage', () => {
    expect(summarizeSlot(slot({}), undefined, now, 'ctx 12%')).toEqual({
      state: 'idle', detail: 'ctx 12%',
    });
  });
  it('idle without known context shows —', () => {
    expect(summarizeSlot(slot({}), undefined, now, null)).toEqual({
      state: 'idle', detail: '—',
    });
  });
  it('processing shows prompt percentage', () => {
    const s = slot({ state: 'prompt-eval', prompt_done: 4200, prompt_total: 8400 });
    expect(summarizeSlot(s, undefined, now, null)).toEqual({
      state: 'processing', detail: '50%',
    });
  });
  it('processing adds the eval rate between samples', () => {
    const s = slot({ state: 'prompt-eval', prompt_done: 14200, prompt_total: 20000 });
    const prev = { prompt_done: 10200, gen_decoded: 0, ts: now - 2000 };
    expect(summarizeSlot(s, prev, now, null)).toEqual({
      state: 'processing', detail: '71% · 2000 tok/s',
    });
  });
  it('generating shows the generation rate between samples', () => {
    const s = slot({ state: 'generating', gen_decoded: 610 });
    const prev = { prompt_done: 57, gen_decoded: 410, ts: now - 5000 };
    expect(summarizeSlot(s, prev, now, null)).toEqual({
      state: 'generating', detail: '40 tok/s',
    });
  });
  it('generating without a previous sample says starting…', () => {
    const s = slot({ state: 'generating', gen_decoded: 3 });
    expect(summarizeSlot(s, undefined, now, null)).toEqual({
      state: 'generating', detail: 'starting…',
    });
  });
});
