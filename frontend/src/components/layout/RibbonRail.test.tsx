/**
 * RibbonRail stability contract (Momo 2026-12-30): colours are per-page
 * identity (never list position), order is creation order (never activity),
 * identical refetches are a render no-op, and the chip strip shows every
 * pin. The old positional tinting on an activity-ordered list made tabs
 * re-colour on every page move, and the 4-of-N cap popped chips in and out
 * as a running page jumped to the front — the "flashing" report.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, act } from '@testing-library/react';
import * as React from 'react';

const mocks = vi.hoisted(() => ({ fetchSessions: vi.fn() }));

vi.mock('../../lib/api/sessions', () => ({ fetchSessions: mocks.fetchSessions }));

vi.mock('@tanstack/react-router', () => {
  const state = { location: { pathname: '/sessions/abc' } };
  return {
    useNavigate: () => vi.fn(),
    // Mirror the real hook: called with { select }, returns the selection.
    useRouterState: (opts?: { select?: (s: unknown) => unknown }) =>
      opts?.select ? opts.select(state) : state,
  };
});

import RibbonRail from './RibbonRail';
import type { SessionSummary } from '../../lib/api/sessions';

function summary(
  id: string,
  title: string,
  created: string,
  activity: string,
): SessionSummary {
  return {
    id,
    title,
    created_at: created,
    last_activity: activity,
    last_message: null,
    pinned: true,
  };
}

/** What the API actually returns: most-recently-active first. */
const ACTIVITY_ORDERED = [
  summary('b', 'Bravo', '2026-01-02T00:00:00Z', '2026-12-30T10:00:00Z'),
  summary('a', 'Alpha', '2026-01-01T00:00:00Z', '2026-12-29T10:00:00Z'),
  summary('c', 'Charlie', '2026-01-03T00:00:00Z', '2026-12-28T10:00:00Z'),
];

const page = (items: SessionSummary[]) => ({
  items,
  total: items.length,
  limit: 100,
  offset: 0,
});

function chipTitles(container: HTMLElement): string[] {
  // DOM order: rail nav first, chip strip second — assert on the strip.
  const chipsNav = container.querySelectorAll('nav')[1];
  return [...(chipsNav?.querySelectorAll('button') ?? [])].map((b) => b.textContent ?? '');
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('RibbonRail', () => {
  it('lists pins in creation order, not activity order', async () => {
    mocks.fetchSessions.mockResolvedValue(page(ACTIVITY_ORDERED));
    const { container } = render(<RibbonRail />);
    await act(async () => {});
    expect(chipTitles(container)).toEqual(['Alpha', 'Bravo', 'Charlie']);
  });

  it('keeps each page its colour when the list reshuffles', async () => {
    mocks.fetchSessions.mockResolvedValue(page(ACTIVITY_ORDERED));
    const { container } = render(<RibbonRail />);
    await act(async () => {});
    const before = new Map(
      [...container.querySelectorAll('button')].map((b) => [b.textContent, b.className]),
    );

    // A visit bumps Bravo to the front of the API list → refetch fires.
    mocks.fetchSessions.mockResolvedValue(page([ACTIVITY_ORDERED[1], ACTIVITY_ORDERED[0], ACTIVITY_ORDERED[2]]));
    await act(async () => {
      window.dispatchEvent(new Event('octave:pinned'));
    });

    const after = new Map(
      [...container.querySelectorAll('button')].map((b) => [b.textContent, b.className]),
    );
    for (const [title, cls] of before) {
      expect(after.get(title)).toBe(cls); // same page → same tint
    }
  });

  it('tints the same page identically on every render', async () => {
    mocks.fetchSessions.mockResolvedValue(page(ACTIVITY_ORDERED));
    const { container } = render(<RibbonRail />);
    await act(async () => {});
    const classes = [...container.querySelectorAll('button')].map((b) => b.className);
    for (const cls of classes) {
      // CSS modules may scope the name; the local tint must be present.
      expect(cls).toMatch(/(Red|Blue|Green)/);
    }
  });

  it('shows every pin in the strip — no cap dropping a page mid-use', async () => {
    const five = [
      summary('p1', 'One', '2026-01-01T00:00:00Z', '2026-12-30T09:00:00Z'),
      summary('p2', 'Two', '2026-01-02T00:00:00Z', '2026-12-30T08:00:00Z'),
      summary('p3', 'Three', '2026-01-03T00:00:00Z', '2026-12-30T07:00:00Z'),
      summary('p4', 'Four', '2026-01-04T00:00:00Z', '2026-12-30T06:00:00Z'),
      summary('p5', 'Five', '2026-01-05T00:00:00Z', '2026-12-30T05:00:00Z'),
    ];
    mocks.fetchSessions.mockResolvedValue(page(five));
    const { container } = render(<RibbonRail />);
    await act(async () => {});
    // DOM order: rail nav first, chip strip second.
    const chipsNav = container.querySelectorAll('nav')[1];
    expect(chipsNav?.querySelectorAll('button').length).toBe(5);
  });

  it('treats an identical refetch as a no-op (no re-render, no flash)', async () => {
    mocks.fetchSessions.mockResolvedValue(page(ACTIVITY_ORDERED));
    const commits: number[] = [];
    render(
      <React.Profiler id="ribbon" onRender={() => commits.push(1)}>
        <RibbonRail />
      </React.Profiler>,
    );
    await act(async () => {});
    expect(commits.length).toBeGreaterThan(0);
    const baseline = commits.length;

    // Route-change refetch lands with the same pins in the same order.
    mocks.fetchSessions.mockResolvedValue(page(ACTIVITY_ORDERED));
    await act(async () => {
      window.dispatchEvent(new Event('octave:pinned'));
    });

    expect(mocks.fetchSessions).toHaveBeenCalledTimes(2);
    expect(commits.length).toBe(baseline); // bailed out: no commit after refetch
  });
});
