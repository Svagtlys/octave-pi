import { useEffect, type RefObject } from 'react';
import { useMedia } from './useMedia';

/**
 * Mobile browsers (Chrome Android, iOS Safari) auto-hide their address bar
 * only when the DOCUMENT scrolls — a fixed 100dvh app shell with an inner
 * scroller never moves the root, so the bar stays up and eats the composer
 * (Momo, 2026-12-29: "the browser keeps the address bar open, it hides the
 * send button").
 *
 * Fix without touching our proven one-finger inner scroller: grow <body> to
 * the scroller's content height so the document becomes scrollable, and
 * mirror the scroller's position onto window scroll. The fixed shell covers
 * the viewport and the scroller sets overscroll-behavior:contain, so the
 * user never touches the document scroller directly — only the browser's
 * toolbar logic sees it. Scroll down → bar hides; back to top → it returns.
 *
 * Phones only (≤767 px): at ≥768 px we apply html{zoom}, whose interplay
 * with viewport/scroll units is device-dependent — revisit there once
 * verified on a real tablet.
 */
export function attachRootScrollMirror(el: HTMLElement): () => void {
  const sync = () => {
    if (el.scrollHeight > el.clientHeight + 4) {
      document.body.style.height = `${el.scrollHeight}px`;
      window.scrollTo(0, el.scrollTop);
    } else {
      document.body.style.height = '';
    }
  };

  sync();
  el.addEventListener('scroll', sync, { passive: true });

  let ro: ResizeObserver | null = null;
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(sync);
    ro.observe(el);
  }

  return () => {
    el.removeEventListener('scroll', sync);
    ro?.disconnect();
    document.body.style.height = '';
    window.scrollTo(0, 0);
  };
}

/**
 * Hook form for components that own a scroller (the chat transcript).
 * Inert above the phone breakpoint, when the element isn't mounted yet,
 * or while `active` is false (call it with the view's ready state — the
 * scroller div only exists then).
 */
export function useRootScrollMirror(
  ref: RefObject<HTMLElement | null>,
  active = true,
): void {
  const isPhone = useMedia('(max-width: 767px)');

  useEffect(() => {
    if (!isPhone || !active) return;
    const el = ref.current;
    if (!el) return;
    return attachRootScrollMirror(el);
  }, [ref, isPhone, active]);
}
