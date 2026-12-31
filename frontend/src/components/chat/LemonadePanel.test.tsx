import { describe, expect, it } from 'vitest';
import { attributeSlots, pickPageSlot, slotsForRun, type BaselineSlot } from './LemonadePanel';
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

describe('slotsForRun (§12.1 tier 1 — exact, x_lemonade_context)', () => {
  it('returns the single slot that served this run', () => {
    expect(slotsForRun([{ slot_id: 0 }, { slot_id: 0 }])).toEqual([0]);
  });
  it('keeps every distinct slot when runs overlapped', () => {
    expect(slotsForRun([{ slot_id: 2 }, { slot_id: 3 }, { slot_id: 2 }])).toEqual([2, 3]);
  });
  it('returns nothing when the proxy saw no completions this run', () => {
    expect(slotsForRun([])).toEqual([]);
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
