import { useEffect, useState } from 'react';

/**
 * matchMedia as a hook (jsdom-safe: falls back when the API is missing).
 * Same shape as AppShell's local copy — extracted so panels can share it.
 */
export function useMedia(query: string, fallback = false): boolean {
  const [on, setOn] = useState(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia(query).matches
      : fallback,
  );

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia(query);
    setOn(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setOn(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, [query]);

  return on;
}
