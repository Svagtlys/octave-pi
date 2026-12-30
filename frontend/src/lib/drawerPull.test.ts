import { describe, expect, it } from 'vitest';
import { decideRelease } from './drawerPull';

describe('decideRelease (drawer pull gesture)', () => {
  it('position past the midpoint opens, below closes', () => {
    expect(decideRelease(0.6, 0)).toBe(true);
    expect(decideRelease(0.4, 0)).toBe(false);
  });

  it('a fast flick in the opening direction wins even from a short pull', () => {
    expect(decideRelease(0.1, 0.5)).toBe(true);
  });

  it('a fast flick back wins even from past the midpoint', () => {
    expect(decideRelease(0.9, -0.5)).toBe(false);
  });

  it('slow drags always fall back to the position rule', () => {
    expect(decideRelease(0.2, 0.2)).toBe(false); // < flick threshold
    expect(decideRelease(0.8, -0.2)).toBe(true);
  });
});
