import { useEffect, useRef, useState } from 'react';
import {
  fetchLemonadeSlots,
  fetchRecentCompletions,
  type LemonadeSlot,
  type ProxyCompletion,
} from '../../lib/api/client';
import styles from './LemonadePanel.module.css';

/**
 * uiux §12.1 — this page's inference, exactly (Momo 2026-12-31).
 *
 * Slot identity comes from the server itself: Lemonade stamps every
 * completion with ``x_lemonade_context.slot_id``; Octave's LLM proxy
 * (pi → /api/llm/* → Lemonade) records it per completion. Asking
 * "which slots served completions during THIS run's window" is therefore
 * exact — no prompt-size guessing, no 'maybe'. If several slots appear the
 * runs overlapped and we say so instead of picking. Pure on purpose —
 * unit-tested without React.
 */
export function slotsForRun(completions: ProxyCompletion[]): number[] {
  const seen = new Set<number>();
  const out: number[] = [];
  for (const c of completions) {
    if (!seen.has(c.slot_id)) {
      seen.add(c.slot_id);
      out.push(c.slot_id);
    }
  }
  return out;
}

const POLL_MS_RUNNING = 3000;
const POLL_MS_IDLE = 15000;

export default function LemonadePanel({ running }: { running: boolean }) {
  const [slots, setSlots] = useState<LemonadeSlot[] | null>(null);
  const [ts, setTs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mySlotIds, setMySlotIds] = useState<number[]>([]);

  const runningRef = useRef(false);
  const runStartRef = useRef(0);

  useEffect(() => {
    if (running && !runningRef.current) {
      // Run start: window for the exact slot lookup (unix seconds).
      runStartRef.current = Date.now() / 1000;
    }
    runningRef.current = running;
    if (!running) setMySlotIds([]);
  }, [running]);

  useEffect(() => {
    let stop = false;
    async function tick() {
      try {
        const r = await fetchLemonadeSlots();
        if (stop) return;
        setSlots(r.slots);
        setTs(r.ts);
        setError(null);
        if (runningRef.current) {
          const c = await fetchRecentCompletions(runStartRef.current);
          if (!stop) setMySlotIds(slotsForRun(c.completions));
        } else {
          setMySlotIds([]);
        }
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : 'lemonade unreachable');
      }
    }
    tick();
    const iv = window.setInterval(tick, running ? POLL_MS_RUNNING : POLL_MS_IDLE);
    return () => {
      stop = true;
      window.clearInterval(iv);
    };
  }, [running]);

  const mine = (slots ?? []).filter((s) => mySlotIds.includes(s.id));

  function slotRow(s: LemonadeSlot) {
    const pct =
      s.state === 'prompt-eval' && s.prompt_total > 0
        ? Math.min(100, Math.round((s.prompt_done / s.prompt_total) * 100))
        : null;
    const genPct =
      s.state === 'generating' && s.gen_remain != null
        ? Math.min(99, Math.round((s.gen_decoded / (s.gen_decoded + s.gen_remain)) * 100))
        : null;
    return (
      <div key={s.id} className={styles.row}>
        <span className={`${styles.state} ${s.state !== 'idle' ? styles.busy : ''}`}>{s.state}</span>
        {(pct != null || genPct != null) && (
          <span className={styles.bar}>
            <span
              className={`${styles.fill} ${genPct != null ? styles.pulse : ''}`}
              style={{ width: `${pct ?? genPct}%` }}
            />
          </span>
        )}
        {s.state === 'generating' && s.gen_remain == null && (
          <span className={styles.bar}>
            <span className={`${styles.fill} ${styles.pulse}`} style={{ width: '60%' }} />
          </span>
        )}
        <span className={styles.meta}>
          {s.state === 'prompt-eval' && `${s.prompt_done}/${s.prompt_total} tok`}
          {s.state === 'generating' &&
            (s.gen_remain != null
              ? `${s.gen_decoded}/${s.gen_decoded + s.gen_remain} tok`
              : `${s.gen_decoded} tok`)}
          {s.task != null && ` · t${s.task}`}
        </span>
      </div>
    );
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.head}>
        <span>Lemonade · this page</span>
        {ts && !error && <span className={styles.ts}>{new Date(ts).toLocaleTimeString()}</span>}
      </div>

      {error ? (
        <p className={styles.err}>{error}</p>
      ) : mine.length > 0 ? (
        <>
          {mine.map(slotRow)}
          {mine.length > 1 && (
            <p className={styles.note}>two slots served this run — concurrent work.</p>
          )}
        </>
      ) : (
        <p className={styles.empty}>{running ? 'no inference yet this run' : 'not running'}</p>
      )}
    </div>
  );
}
