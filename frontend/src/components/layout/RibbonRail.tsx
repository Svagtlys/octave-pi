// RibbonRail — pinned pages hang off the page edge (Notebook UI). Desktop:
// vertical ribbons at the right margin of the page column. ≤900px: the same
// pins become a horizontal chip strip (CSS handles the switch). Refetches on
// route changes and on the 'octave:pinned' window event (fired by the pin
// button in the page header).
//
// Stability contract (Momo 2026-12-30): the strip must NOT shuffle or
// re-colour while you work. Two old bugs: (1) colours were assigned by
// LIST POSITION (i % N) on a most-recently-activity list, so every tab
// changed colour whenever a page was visited; (2) the 4-of-5 cap cut a
// different page out of the strip after each reshuffle, so chips visibly
// popped in and out — "flashing as if a new one starts". Colours are now
// per-page identity (hash of the session id), order is creation order,
// and identical refetches are a render no-op.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import { fetchSessions, type SessionSummary } from '../../lib/api/sessions';
import styles from './RibbonRail.module.css';

export const PINNED_EVENT = 'octave:pinned';
const RIBBON_COLORS = ['ribbonRed', 'ribbonBlue', 'ribbonGreen'] as const;
/** Vertical rail only — the mobile chip strip is a scroll row and shows all. */
const RAIL_MAX = 6;

/** Colour is IDENTITY, not position: a page keeps its tint forever,
 *  wherever it sits in the strip. Deterministic hash — no storage needed. */
function colorFor(id: string): string {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return styles[RIBBON_COLORS[h % RIBBON_COLORS.length]];
}

/** Pinned subset in CREATION order: the API list is most-recently-active
 *  first, so sorting by it made the active page jump to the front on every
 *  visit and reshuffled the strip under the fingers. Ties → id, for a
 *  deterministic order even if two pages share a created_at second. */
function stablePins(items: SessionSummary[]): SessionSummary[] {
  return items
    .filter((s) => s.pinned)
    .sort((a, b) =>
      a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id.localeCompare(b.id)
    );
}

export default function RibbonRail() {
  const [pinned, setPinned] = useState<SessionSummary[]>([]);
  // Render-no-op guard (Momo 2026-12-30 "flash" report): React 19 does not
  // reliably bail out when a function-updater returns the same state ref,
  // so no-change refetches are skipped BEFORE setState — zero renders.
  const seenRef = useRef('');
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const navigate = useNavigate();

  const load = useCallback(() => {
    fetchSessions(100)
      .then((page) => {
        const next = stablePins(page.items);
        const sig = next.map((s) => s.id).join('|');
        if (sig === seenRef.current) return; // same pins, same order → no render
        seenRef.current = sig;
        setPinned(next);
      })
      .catch(() => undefined); // the rail is decoration until it answers
  }, []);

  useEffect(() => {
    load();
  }, [load, pathname]);

  useEffect(() => {
    const refresh = () => load();
    window.addEventListener(PINNED_EVENT, refresh);
    return () => window.removeEventListener(PINNED_EVENT, refresh);
  }, [load]);

  if (pinned.length === 0) return null;
  const railShown = pinned.slice(0, RAIL_MAX);

  const go = (id: string) =>
    void navigate({ to: '/sessions/$sessionId', params: { sessionId: id } });

  return (
    <>
      <nav className={styles.rail} aria-label="Pinned pages">
        {railShown.map((s) => (
          <button
            key={s.id}
            type="button"
            className={`${styles.ribbon} ${colorFor(s.id)}`}
            title={s.title ?? 'Untitled page'}
            onClick={() => go(s.id)}
          >
            {(s.title ?? 'Untitled').slice(0, 12)}
          </button>
        ))}
      </nav>
      <nav className={styles.chips} aria-label="Pinned pages">
        {pinned.map((s) => (
          <button
            key={s.id}
            type="button"
            className={`${styles.chip} ${colorFor(s.id)}`}
            onClick={() => go(s.id)}
          >
            {(s.title ?? 'Untitled').slice(0, 18)}
          </button>
        ))}
      </nav>
    </>
  );
}
