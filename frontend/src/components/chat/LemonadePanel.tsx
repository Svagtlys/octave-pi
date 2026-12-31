import { useEffect, useRef, useState } from 'react';
import {
  fetchLemonadeSlots,
  fetchRecentCompletions,
  type LemonadeSlot,
} from '../../lib/api/client';
import styles from './LemonadePanel.module.css';

/**
 * uiux §12.1 — this page's inference (Momo 2026-12-31), two-tier:
 *
 * 1. EXACT — if the LLM proxy recorded `x_lemonade_context.slot_id` for
 *    completions in this run's window, that slot is this page's. Server-
 *    declared, no guessing. (Note: the current Lemonade build does not emit
 *    x_lemonade_context — verified 2026-12-31 across models, streamed and
 *    not — so tier 2 carries today; tier 1 lights up when it does.)
 * 2. HEURISTIC — otherwise: the slot whose task changed or prompt grew since
 *    this run's idle baseline, largest prompt wins (chat work > utility).
 *
 * Never shows "maybe", never shows another page's slot as fact: with no
 * candidate at all it says "no inference yet this run".
 */

export type BaselineSlot = { id: number; task: number | null; prompt_total: number };

/** Slots whose work started or grew since the run's idle snapshot. */
export function attributeSlots(
  slots: LemonadeSlot[],
  baseline: Map<number, BaselineSlot>,
): LemonadeSlot[] {
  return slots.filter((s) => {
    const b = baseline.get(s.id);
    if (!b) return s.state !== 'idle' && s.task != null; // new slot appeared mid-run
    if (s.task != null && b.task != null && s.task !== b.task) return true; // new task
    if ((s.prompt_total ?? 0) > (b.prompt_total ?? 0)) return true; // prompt grew
    return false;
  });
}

/** Among candidates, the chat work: largest prompt. */
export function pickPageSlot(candidates: LemonadeSlot[]): LemonadeSlot | null {
  let best: LemonadeSlot | null = null;
  for (const s of candidates) {
    if (!best || (s.prompt_total ?? 0) > (best.prompt_total ?? 0)) best = s;
  }
  return best;
}

export type CompletionRecord = { ts: number; slot_id: number };
export type ResolveResult = { ids: number[]; exact: boolean; shared: boolean };

/**
 * Tier 1 — server-declared attribution. The relay logs every completion
 * with the slot Lemonade assigned it (x_lemonade_context.slot_id).
 * Earliest completion at/after this run's start is this page's; if the
 * window also touched other slots, say so honestly instead of guessing.
 */
export function resolveMineFromLog(
  completions: CompletionRecord[],
  runStart: number,
): ResolveResult {
  const inWindow = completions
    .filter((c) => c.ts >= runStart)
    .sort((a, b) => a.ts - b.ts);
  if (inWindow.length === 0) return { ids: [], exact: false, shared: false };
  const distinct = [...new Set(inWindow.map((c) => c.slot_id))];
  if (distinct.length === 1) return { ids: distinct, exact: true, shared: false };
  return { ids: distinct, exact: true, shared: true };
}

const POLL_MS_RUNNING = 3000;
const POLL_MS_IDLE = 15000;

export default function LemonadePanel({ running }: { running: boolean }) {
  const [slots, setSlots] = useState<LemonadeSlot[] | null>(null);
  const [ts, setTs] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runningRef = useRef(false);
  const runStartRef = useRef(0);
  const baselineRef = useRef<Map<number, BaselineSlot>>(new Map());

  useEffect(() => {
    if (running && !runningRef.current) {
      // Run start: window for the exact lookup + freeze the idle baseline.
      runStartRef.current = Date.now() / 1000;
      baselineRef.current = new Map(
        (slots ?? []).map((s) => [s.id, { id: s.id, task: s.task ?? null, prompt_total: s.prompt_total ?? 0 }]),
      );
    }
    runningRef.current = running;
  }, [running, slots]);

  useEffect(() => {
    let stop = false;
    async function tick() {
      try {
        const r = await fetchLemonadeSlots();
        if (stop) return;
        setSlots(r.slots);
        setTs(r.ts);
        setError(null);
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

  // Resolve this page's slot: exact (relay log) first, heuristic second.
  async function resolveMine(): Promise<ResolveResult> {
    if (!runningRef.current) return { ids: [], exact: false, shared: false };
    try {
      const c = await fetchRecentCompletions(runStartRef.current);
      const r = resolveMineFromLog(c.completions, runStartRef.current);
      if (r.ids.length > 0) return r;
    } catch {
      // relay log unavailable — fall through to heuristic
    }
    const pick = pickPageSlot(attributeSlots(slots ?? [], baselineRef.current));
    return { ids: pick ? [pick.id] : [], exact: false, shared: false };
  }

  const [mine, setMine] = useState<ResolveResult>({ ids: [], exact: false, shared: false });
  useEffect(() => {
    let stop = false;
    async function loop() {
      const m = await resolveMine();
      if (!stop) setMine(m);
    }
    loop();
    const iv = window.setInterval(loop, running ? POLL_MS_RUNNING : POLL_MS_IDLE);
    return () => {
      stop = true;
      window.clearInterval(iv);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, slots]);

  const mySlots = (slots ?? []).filter((s) => mine.ids.includes(s.id));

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
      ) : mySlots.length > 0 ? (
        <>
          {mySlots.map(slotRow)}
          {mine.shared && (
            <p className={styles.note}>concurrent runs in this window — all involved slots shown.</p>
          )}
        </>
      ) : (
        <p className={styles.empty}>{running ? 'no inference yet this run' : 'not running'}</p>
      )}
    </div>
  );
}
