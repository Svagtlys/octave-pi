import { describe, expect, it } from 'vitest';
import { slotsForRun } from './LemonadePanel';
import type { ProxyCompletion } from '../../lib/api/client';

const c = (ts: number, slot_id: number): ProxyCompletion => ({ ts, slot_id });

describe('slotsForRun (§12.1 — exact slot via x_lemonade_context)', () => {
  it('returns the single slot that served this run', () => {
    expect(slotsForRun([c(1, 0), c(2, 0)])).toEqual([0]);
  });

  it('keeps every distinct slot when runs overlapped', () => {
    expect(slotsForRun([c(1, 2), c(1.5, 3), c(2, 2)])).toEqual([2, 3]);
  });

  it('returns nothing when the proxy saw no completions this run', () => {
    expect(slotsForRun([])).toEqual([]);
  });

  it('preserves first-seen order (stable rendering)', () => {
    expect(slotsForRun([c(1, 3), c(2, 1)])).toEqual([3, 1]);
  });
});
