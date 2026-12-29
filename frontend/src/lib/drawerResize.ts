import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * Drawer resize (uiux §1.10): a full-height edge drawer on a phone covers
 * most of the screen, so instead of only "open/closed" it can be squeezed:
 * drag its inner edge to resize, arrow keys nudge it (the arrow points
 * where the handle moves), double-tap resets to the CSS default. The width
 * persists per device (localStorage) — the drawer stays open but stops
 * blocking the view.
 *
 * `side` is the screen edge the drawer grows from: 'right' (context dock)
 * or 'left' (margin notes). Only active in overlay mode (`enabled`) — the
 * docked desktop column keeps its furniture-owned width.
 */

const MIN_W = 160;
/** Baseline for keyboard nudges before the user has ever dragged. */
const DEFAULT_W = 240;
const MAX_FRAC = 0.9;

function clampWidth(v: number, innerW: number): number {
  const max = Math.max(MIN_W + 40, Math.round(innerW * MAX_FRAC));
  return Math.round(Math.min(Math.max(v, MIN_W), max));
}

export interface DrawerResizeHandleProps {
  role: 'separator';
  'aria-orientation': 'vertical';
  'aria-label': string;
  tabIndex: number;
  onPointerDown: (e: React.PointerEvent) => void;
  onKeyDown: (e: React.KeyboardEvent) => void;
  onDoubleClick: () => void;
}

export interface DrawerResize {
  /** Current width in px, or null = CSS default (never resized/reset). */
  width: number | null;
  /** Spread onto the panel root — inline width while overlay + resized. */
  style: React.CSSProperties | undefined;
  /** Spread onto a thin full-height handle at the drawer's inner edge. */
  handleProps: DrawerResizeHandleProps;
}

export function useDrawerResize(
  storageKey: string,
  side: 'left' | 'right',
  label: string,
  enabled: boolean,
): DrawerResize {
  const [width, setWidth] = useState<number | null>(null);
  const widthRef = useRef<number | null>(null);
  const draggingRef = useRef(false);

  // Restore a persisted width (overlay mode only).
  useEffect(() => {
    if (!enabled) return;
    try {
      const v = Number(window.localStorage.getItem(storageKey));
      if (Number.isFinite(v) && v > 0) setWidth(v);
    } catch {
      /* storage unavailable (private mode) — stay at CSS default */
    }
  }, [enabled, storageKey]);

  const commit = useCallback(
    (w: number | null) => {
      widthRef.current = w;
      setWidth(w);
      try {
        if (w === null) window.localStorage.removeItem(storageKey);
        else window.localStorage.setItem(storageKey, String(Math.round(w)));
      } catch {
        /* ignore */
      }
    },
    [storageKey],
  );

  const onPointerDown = useCallback(
    (e: React.PointerEvent) => {
      if (!enabled) return;
      e.preventDefault();
      draggingRef.current = true;

      const move = (ev: MouseEvent) => {
        if (!draggingRef.current) return;
        const innerW = window.innerWidth || 1024;
        commit(
          side === 'right'
            ? clampWidth(innerW - ev.clientX, innerW)
            : clampWidth(ev.clientX, innerW),
        );
      };
      const stop = () => {
        draggingRef.current = false;
        window.removeEventListener('pointermove', move);
        window.removeEventListener('mousemove', move);
        window.removeEventListener('pointerup', stop);
        window.removeEventListener('mouseup', stop);
        window.removeEventListener('pointercancel', stop);
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('mousemove', move);
      window.addEventListener('pointerup', stop);
      window.addEventListener('mouseup', stop);
      window.addEventListener('pointercancel', stop);
    },
    [enabled, side, commit],
  );

  const onKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!enabled) return;
      // The arrow points where the handle moves.
      let delta: number | null = null;
      if (side === 'right') {
        if (e.key === 'ArrowLeft') delta = 16;
        else if (e.key === 'ArrowRight') delta = -16;
      } else {
        if (e.key === 'ArrowRight') delta = 16;
        else if (e.key === 'ArrowLeft') delta = -16;
      }
      if (delta === null) return;
      e.preventDefault();
      const innerW = window.innerWidth || 1024;
      commit(clampWidth((widthRef.current ?? DEFAULT_W) + delta, innerW));
    },
    [enabled, side, commit],
  );

  const onDoubleClick = useCallback(() => {
    if (enabled) commit(null);
  }, [enabled, commit]);

  return {
    width,
    style: enabled && width !== null ? { width } : undefined,
    handleProps: {
      role: 'separator',
      'aria-orientation': 'vertical',
      'aria-label': `${label} — drag to resize, arrow keys to nudge, double-tap to reset`,
      tabIndex: enabled ? 0 : -1,
      onPointerDown,
      onKeyDown,
      onDoubleClick,
    },
  };
}
