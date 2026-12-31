import { describe, expect, it } from 'vitest';
import {
  attributeSlots,
  pickPageSlot,
  resolveMineFromLog,
  type BaselineSlot,
} from './LemonadePanel';
import type { LemonadeSlot } from '../../lib/api/client';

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
