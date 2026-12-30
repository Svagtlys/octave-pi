import { describe, expect, it } from 'vitest';
import { attributeSlots } from './LemonadePanel';
import type { LemonadeSlot } from '../../lib/api/client';

function slot(id: number, state: LemonadeSlot['state'], task: number | null): LemonadeSlot {
  return { id, state, task, prompt_done: 0, prompt_total: 0, gen_decoded: 0 };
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

  it('flags every slot that did new work (ambiguous run)', () => {
    const baseline = new Map<number, number | null>([
      [0, 1],
      [2, 5],
    ]);
    const slots = [slot(0, 'generating', 9), slot(2, 'prompt-eval', 7)];
    expect(attributeSlots(slots, baseline).sort()).toEqual([0, 2]);
  });
});
