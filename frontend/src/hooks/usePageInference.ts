import { useEffect, useRef, useState } from 'react';
import { fetchLemonadeSlots, fetchRecentCompletions } from '../lib/api/client';
import {
  attributeSlots,
  ctxUsageText,
  pickPageSlot,
  resolveMineFromLog,
  summarizeSlot,
  type BaselineSlot,
  type InferenceInfo,
  type SlotSample,
} from '../lib/lemonade';

const POLL_MS_RUNNING = 1500;
const POLL_MS_IDLE = 5000;

/**
 * Per-page inference state for the context card (§12.1).
 *
 * While this page is running, its slot is resolved two ways: tier 1 from
 * the relay log (Lemonade declares which slot served each completion via
 * x_lemonade_context — exact), tier 2 by baseline diffing (fallback when
 * traffic doesn't flow through the relay). When idle, the card shows this
 * page's context usage on the slot it last used — never another session's
 * work: a busy slot while we're idle is someone else's run.
 */
export function usePageInference(running: boolean, connected: boolean) {
  const [info, setInfo] = useState<InferenceInfo>({ state: 'idle', detail: '—' });

  const runningRef = useRef(running);
  // unix seconds — the relay log and resolveMineFromLog share this unit
  const runStartRef = useRef(Math.floor(Date.now() / 1000));
  const baselineRef = useRef<Map<number, BaselineSlot>>(new Map());
  const samplesRef = useRef<Map<number, SlotSample>>(new Map());
  const ctxRef = useRef<{ retained: number | null; capacity: number | null }>({
    retained: null,
    capacity: null,
  });

  // Run start = rising edge of `running`.
  useEffect(() => {
    if (!runningRef.current && running) {
      runStartRef.current = Math.floor(Date.now() / 1000);
    }
    runningRef.current = running;
  }, [running]);

  useEffect(() => {
    if (!connected) return;
    let live = true;
    let timer: number | undefined;

    const ctxText = () =>
      ctxUsageText(ctxRef.current.retained, ctxRef.current.capacity);

    const tick = async () => {
      try {
        const { slots } = await fetchLemonadeSlots();
        if (!live) return;
        const nowMs = Date.now();

        // Idle polls keep a fresh baseline so the heuristic tier can see new work.
        if (!runningRef.current) {
          baselineRef.current = new Map(
            slots.map((s) => [
              s.id,
              { id: s.id, task: s.task ?? null, prompt_total: s.prompt_total },
            ]),
          );
          // Idle: show this page's own context usage, never a busy slot that
          // is now serving another session.
          setInfo({ state: 'idle', detail: ctxText() ?? '—' });
          if (live) {
            timer = window.setTimeout(tick, POLL_MS_IDLE);
          }
          return;
        }

        let ids: number[] = [];
        let shared = false;

        // Tier 1 — relay log (server-declared slot for this page's run).
        try {
          const { completions } = await fetchRecentCompletions(
            runStartRef.current,
          );
          if (!live) return;
          const r = resolveMineFromLog(completions, runStartRef.current);
          if (r.ids.length > 0) {
            ids = r.ids;
            shared = r.shared;
          }
          const last = completions
            .filter((c) => c.ts >= runStartRef.current)
            .sort((a, b) => b.ts - a.ts)[0];
          if (last) {
            ctxRef.current = {
              retained: last.retained_context_tokens ?? null,
              capacity: last.capacity_tokens ?? null,
            };
          }
        } catch {
          // relay log unavailable — heuristic tier below
        }

        // Tier 2 — heuristic: work that started/grew since the idle baseline.
        if (ids.length === 0) {
          const pick = pickPageSlot(attributeSlots(slots, baselineRef.current));
          if (pick) ids = [pick.id];
        }

        const slot =
          ids.length > 0 ? (slots.find((s) => s.id === ids[0]) ?? null) : null;

        if (!slot || slot.state === 'idle') {
          // Running but no work visible on the slot yet — request in flight.
          setInfo({ state: 'idle', detail: 'queued…' });
          return;
        }

        const prev = samplesRef.current.get(slot.id);
        let next = summarizeSlot(slot, prev, nowMs, ctxText());
        if (shared) {
          next = { ...next, detail: `shared · ${next.detail}` };
        }
        samplesRef.current.set(slot.id, {
          prompt_done: slot.prompt_done,
          gen_decoded: slot.gen_decoded,
          ts: nowMs,
        });
        setInfo(next);
      } catch {
        // lemonade or relay unreachable — keep the last known state
      } finally {
        if (live) {
          timer = window.setTimeout(tick, POLL_MS_RUNNING);
        }
      }
    };

    void tick();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [connected]);

  return info;
}
