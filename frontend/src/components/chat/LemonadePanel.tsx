import { useEffect, useRef, useState } from 'react';
import { fetchLemonadeSlots, type LemonadeSlot } from '../../lib/api/client';
import styles from './LemonadePanel.module.css';

/**
 * uiux §12.1 — show THIS page's inference, not the whole server.
 *
 * Momo 2026-12-30: "I only want it to show the lemonade status of the
 * session I'm looking at." So: candidates = slots that started a NEW task
 * after this run began (baseline captured while idle, frozen at run start);
 * among candidates pick the largest-prompt one — chat completions carry tens
 * of thousands of prompt tokens, utility calls (naming/embeddings) tiny.
 * Lemonade assigns task ids server-side and exposes no client-supplied one,
 * so this is best-effort by construction; when nothing qualifies we say so
 * instead of guessing. Pure on purpose — unit-tested without React.
 */
export function attributeSlots(
  slots: LemonadeSlot[],
  baseline: Map<number, number | null>,
): number[] {
  return slots
    .filter((s) => s.state !== 'idle' && s.task != null && baseline.get(s.id) !== s.task)
    .map((s) => s.id);
}

export function pickPageSlot(
  slots: LemonadeSlot[],
  candidates: number[],
): LemonadeSlot | null {
  if (candidates.length === 0) return null;
  const pool = slots.filter((s) => candidates.includes(s.id));
  return [...pool].sort(
    (a, b) => (b.prompt_total ?? 0) - (a.prompt_total ?? 0) || a.id - b.id,
  )[0];
}

const POLL_MS_RUNNING = 3000;
const POLL_MS_IDLE = 15000;

export default function LemonadePanel({ running }: { running: boolean }) {
  const [slots, setSlots] = useState<LemonadeSlot[] | null>(null);
  const [ts, setTs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mineId, setMineId] = useState<number | null>(null);

  const baselineRef = useRef<Map<number, number | null>>(new Map());
  const runningRef = useRef(false);

  useEffect(() => {
    runningRef.current = running;
    if (!running) setMineId(null);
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
        if (!runningRef.current) {
          // Idle: keep the baseline fresh so run-start has a current snapshot.
          baselineRef.current = new Map(r.slots.map((s) => [s.id, s.task ?? null]));
          setMineId(null);
        } else {
          const mine = pickPageSlot(r.slots, attributeSlots(r.slots, baselineRef.current));
          setMineId(mine ? mine.id : null);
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

  const mine = slots?.find((s) => s.id === mineId) ?? null;
  const pct =
    mine && mine.state === 'prompt-eval' && mine.prompt_total > 0
      ? Math.min(100, Math.round((mine.prompt_done / mine.prompt_total) * 100))
      : null;
  const genPct =
    mine && mine.state === 'generating' && mine.gen_remain != null
      ? Math.min(99, Math.round((mine.gen_decoded / (mine.gen_decoded + mine.gen_remain)) * 100))
      : null;

  return (
    <div className={styles.wrap}>
      <div className={styles.head}>
        <span>Lemonade · this page</span>
        {ts && !error && <span className={styles.ts}>{new Date(ts).toLocaleTimeString()}</span>}
      </div>

      {error ? (
        <p className={styles.err}>{error}</p>
      ) : mine ? (
        <div className={styles.row}>
          <span className={`${styles.state} ${mine.state !== 'idle' ? styles.busy : ''}`}>
            {mine.state}
          </span>
          {(pct != null || genPct != null) && (
            <span className={styles.bar}>
              <span
                className={`${styles.fill} ${genPct != null ? styles.pulse : ''}`}
                style={{ width: `${pct ?? genPct}%` }}
              />
            </span>
          )}
          {mine.state === 'generating' && mine.gen_remain == null && (
            <span className={styles.bar}>
              <span className={`${styles.fill} ${styles.pulse}`} style={{ width: '60%' }} />
            </span>
          )}
          <span className={styles.meta}>
            {mine.state === 'prompt-eval' && `${mine.prompt_done}/${mine.prompt_total} tok`}
            {mine.state === 'generating' &&
              (mine.gen_remain != null
                ? `${mine.gen_decoded}/${mine.gen_decoded + mine.gen_remain} tok`
                : `${mine.gen_decoded} tok`)}
            {mine.task != null && ` · t${mine.task}`}
          </span>
        </div>
      ) : (
        <p className={styles.empty}>
          {running ? 'no inference yet this run' : 'not running'}
        </p>
      )}
    </div>
  );
}
