import { useEffect, useRef, useState } from 'react';
import { fetchLemonadeSlots, type LemonadeSlot } from '../../lib/api/client';
import styles from './LemonadePanel.module.css';

/**
 * uiux §12.1 phase 2 — attribute a slot to this page's run by task-id change.
 *
 * `baseline` is the {slotId → taskId} map captured while the page was idle
 * (frozen at the run-start edge). A slot that then carries a DIFFERENT task
 * id did new work during this run, so it is a candidate for serving this
 * page. Lemonade assigns task ids server-side and exposes no client-supplied
 * one, so attribution is best-effort by construction: exactly one candidate
 * → "this page"; several → "maybe" (concurrent session or an embedding hit);
 * none → not attributed yet. Pure on purpose — unit-tested without React.
 */
export function attributeSlots(
  slots: LemonadeSlot[],
  baseline: Map<number, number | null>,
): number[] {
  return slots
    .filter((s) => s.state !== 'idle' && s.task != null && baseline.get(s.id) !== s.task)
    .map((s) => s.id);
}

const POLL_MS_RUNNING = 3000;
const POLL_MS_IDLE = 15000;

/**
 * Live Lemonade (local inference server) status per slot — the "runs on"
 * detail of the This-page card. Polls fast while the page runs, slow while
 * idle (keeping the attribution baseline fresh), and tags whichever slot(s)
 * did new work during this run.
 */
export default function LemonadePanel({ running }: { running: boolean }) {
  const [slots, setSlots] = useState<LemonadeSlot[] | null>(null);
  const [ts, setTs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState<number[]>([]);

  // {slotId → taskId} while idle; frozen at run start. The serving slot's
  // NEW task id will differ from it → that is how we recognise the page's slot.
  const baselineRef = useRef<Map<number, number | null>>(new Map());
  const runningRef = useRef(false);

  useEffect(() => {
    runningRef.current = running;
    if (!running) setMine([]);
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
        const baseline = baselineRef.current;
        if (!runningRef.current) {
          // Idle: keep the baseline fresh so run-start has a current snapshot.
          baselineRef.current = new Map(r.slots.map((s) => [s.id, s.task ?? null]));
          setMine([]);
        } else {
          setMine(attributeSlots(r.slots, baseline));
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

  return (
    <div className={styles.wrap}>
      <div className={styles.head}>
        <span>Lemonade · local inference</span>
        {ts && !error && (
          <span className={styles.ts}>updated {new Date(ts).toLocaleTimeString()}</span>
        )}
      </div>
      {error ? (
        <p className={styles.err}>{error}</p>
      ) : !slots || slots.length === 0 ? (
        <p className={styles.empty}>no slot data yet</p>
      ) : (
        <ul className={styles.list}>
          {slots.map((s) => {
            const isMine = mine.includes(s.id);
            const pct =
              s.state === 'prompt-eval' && s.prompt_total > 0
                ? Math.min(100, Math.round((s.prompt_done / s.prompt_total) * 100))
                : null;
            const genPct =
              s.state === 'generating' && s.gen_remain != null
                ? Math.min(99, Math.round((s.gen_decoded / (s.gen_decoded + s.gen_remain)) * 100))
                : null;
            return (
              <li key={s.id} className={`${styles.row} ${isMine ? styles.mine : ''}`}>
                <span className={styles.id}>{s.id}</span>
                <span className={`${styles.state} ${s.state !== 'idle' ? styles.busy : ''}`}>
                  {s.state}
                </span>
                {pct != null && (
                  <span className={styles.bar}>
                    <span className={styles.fill} style={{ width: `${pct}%` }} />
                  </span>
                )}
                {genPct != null && (
                  <span className={styles.bar}>
                    <span className={`${styles.fill} ${styles.pulse}`} style={{ width: `${genPct}%` }} />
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
                {isMine && <span className={styles.tag}>{mine.length === 1 ? 'this page' : 'maybe'}</span>}
              </li>
            );
          })}
        </ul>
      )}
      {mine.length > 1 && (
        <p className={styles.ambig}>
          several slots did new work this run — can't tell which one serves this page.
        </p>
      )}
    </div>
  );
}
