import { useCallback, useRef, type RefObject } from 'react';

/**
 * Pull-to-open/close for edge drawers (Momo 2026-12-29): grab the pull-out
 * tab and drag it; the drawer follows the finger and snaps open or closed
 * on release — by distance past the midpoint, or by flick if you were fast.
 * Taps (movement under slop) fall through to the button's onClick, so
 * keyboard + screen-reader toggling are untouched.
 */
const SLOP = 8;          // px before a drag takes over from a tap
const FLICK_V = 0.35;    // px/ms — above this, velocity decides the snap
const MID = 0.5;         // midpoint of the drawer width

/** Pure release decision (unit-tested): progress 0=closed..1=open, v in
 * px/ms where + opens. */
export function decideRelease(progress: number, vPxPerMs: number): boolean {
  if (Math.abs(vPxPerMs) >= FLICK_V) return vPxPerMs > 0;
  return progress > MID;
}

export interface DrawerPullOpts {
  side: 'left' | 'right';
  enabled: boolean;
  isOpen: boolean;
  setOpen: (open: boolean) => void;
  unitRef: RefObject<HTMLElement | null>;
}

export function useDrawerPull(o: DrawerPullOpts): {
  onPointerDown: (e: React.PointerEvent<HTMLButtonElement>) => void;
} {
  const st = useRef({ isOpen: o.isOpen, setOpen: o.setOpen });
  st.current = { isOpen: o.isOpen, setOpen: o.setOpen };

  const onPointerDown = useCallback(
    (e: React.PointerEvent<HTMLButtonElement>) => {
      if (!o.enabled || e.button !== 0) return;
      const unit = o.unitRef.current;
      if (!unit) return;
      const startX = e.clientX;
      const startY = e.clientY;
      const startOpen = st.current.isOpen;
      const unitW = unit.getBoundingClientRect().width || 280;
      const dir = o.side === 'left' ? 1 : -1; // +x opens a left drawer
      let dragging = false;
      let lastX = startX;
      const samples: { x: number; t: number }[] = [
        { x: startX, t: performance.now() },
      ];

      const progressAt = (cx: number) =>
        startOpen ? 1 + ((cx - startX) * dir) / unitW : ((cx - startX) * dir) / unitW;

      const apply = (p: number) => {
        const c = Math.min(1.05, Math.max(-0.05, p));
        const x = o.side === 'left' ? (c - 1) * unitW : (1 - c) * unitW;
        unit.style.transition = 'none';
        unit.style.transform = `translateX(${x}px)`;
      };

      const move = (ev: PointerEvent) => {
        if (!dragging) {
          const dx = Math.abs(ev.clientX - startX);
          const dy = Math.abs(ev.clientY - startY);
          if (dy > SLOP && dy > dx) return; // vertical first: scroll intent
          if (dx < SLOP) return;
          dragging = true;
          document.body.style.userSelect = 'none';
        }
        lastX = ev.clientX;
        ev.preventDefault();
        const now = performance.now();
        samples.push({ x: ev.clientX, t: now });
        while (samples.length > 2 && now - samples[0].t > 100) samples.shift();
        apply(progressAt(ev.clientX));
      };
      const finish = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', finish);
        window.removeEventListener('pointercancel', cancel);
        document.body.style.userSelect = '';
        if (!dragging) return; // pure tap -> the button's onClick toggles
        const p = Math.min(1, Math.max(0, progressAt(lastX)));
        let v = 0;
        if (samples.length > 1) {
          const a = samples[0], b = samples[samples.length - 1];
          if (b.t - a.t > 16) v = ((b.x - a.x) * dir) / (b.t - a.t);
        }
        const openNow = decideRelease(p, v);
        // The gesture already committed the state — swallow the click this
        // pointerup will synthesize on the tab button (double toggle).
        window.addEventListener(
          'click',
          (ce) => { ce.stopPropagation(); ce.preventDefault(); },
          { capture: true, once: true },
        );
        st.current.setOpen(openNow);
        // Animate from wherever the finger left it to the committed state,
        // then let the stylesheet own the transform again.
        const target = openNow ? 0 : o.side === 'left' ? -unitW : unitW;
        void unit.offsetHeight;
        unit.style.transition = 'transform 0.2s ease';
        unit.style.transform = `translateX(${target}px)`;
        const done = () => {
          unit.style.transition = '';
          unit.style.transform = '';
        };
        unit.addEventListener('transitionend', done, { once: true });
        window.setTimeout(done, 300); // fallback (reduced motion, etc.)
      };
      const cancel = () => finish();
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', cancel);
      window.addEventListener('pointercancel', cancel);
    },
    [o.enabled, o.side, o.unitRef],
  );

  return { onPointerDown };
}
