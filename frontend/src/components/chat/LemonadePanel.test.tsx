import { describe, expect, it } from 'vitest';
import { attributeSlots, pickPageSlot } from './LemonadePanel';
import type { LemonadeSlot } from '../../lib/api/client';

function slot(
  id: number,
  state: LemonadeSlot['state'],
  task: number | null,
  prompt_total = 0,
): LemonadeSlot {
  return { id, state, task, prompt_done: 0, prompt_total, gen_decoded: 0 };
}

describe('attributeSlots (§12.1 session→slot mapping)', () => {
  it('flags a busy slot whose task id changed since the idle baseline', () => {
    const baseline = new Map<number, number | null>([
      [0, 100],
      [1, 200],
    ]);
    const slots = [slot(0, 'generating', 300), slot(1, 'prompt-eval', 200)];
    expect(attributeSlots(slots, baseline)).toEqual([0]);
  });

  it('ignores a busy slot still on its pre-run task (stale/embedding work)', () => {
    const baseline = new Map<number, number | null>([[0, 100]]);
    expect(attributeSlots([slot(0, 'generating', 100)], baseline)).toEqual([]);
  });

  it('ignores idle slots even with a fresh task id', () => {
    const baseline = new Map<number, number | null>([[0, 100]]);
    expect(attributeSlots([slot(0, 'idle', 999)], baseline)).toEqual([]);
  });

  it('ignores busy slots with no task id to compare', () => {
    const baseline = new Map<number, number | null>([[0, 100]]);
    expect(attributeSlots([slot(0, 'generating', null)], baseline)).toEqual([]);
  });
});

describe('pickPageSlot — this page only (Momo 2026-12-30)', () => {
  it('picks the largest-prompt candidate (chat beat utility calls)', () => {
    const slots = [slot(0, 'generating', 300, 50779), slot(2, 'prompt-eval', 301, 214)];
    expect(pickPageSlot(slots, [0, 2])?.id).toBe(0);
  });

  it('returns null with no candidates (nothing to show, no guessing)', () => {
    const slots = [slot(0, 'idle', null)];
    expect(pickPageSlot(slots, [])).toBeNull();
  });

  it('breaks prompt-size ties by slot id (stable across polls)', () => {
    const slots = [slot(3, 'generating', 1, 500), slot(1, 'generating', 2, 500)];
    expect(pickPageSlot(slots, [3, 1])?.id).toBe(1);
  });
});
