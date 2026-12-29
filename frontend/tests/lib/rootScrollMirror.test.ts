import { afterEach, describe, expect, it, vi } from 'vitest';
import { attachRootScrollMirror } from '../../src/lib/rootScrollMirror';

/** Minimal stand-in for the transcript scroller. */
function fakeScroller({
  scrollHeight = 5000,
  clientHeight = 800,
}: {
  scrollHeight?: number;
  clientHeight?: number; } = {}) {
  const el = {
    scrollHeight,
    clientHeight,
    scrollTop: 0,
    listeners: {} as Record<string, Array<() => void>>,
    addEventListener(type: string, fn: () => void) {
      (this.listeners[type] ??= []).push(fn);
    },
    removeEventListener(type: string, fn: () => void) {
      this.listeners[type] = (this.listeners[type] ?? []).filter((f) => f !== fn);
    },
    fire(type: string) {
      (this.listeners[type] ?? []).forEach((fn) => fn());
    },
  };
  return el as unknown as HTMLElement;
}

afterEach(() => {
  document.body.style.height = '';
  vi.restoreAllMocks();
});

describe('attachRootScrollMirror', () => {
  it('grows the document to the transcript and mirrors its scroll position', () => {
    const el = fakeScroller();
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});

    const detach = attachRootScrollMirror(el);
    expect(document.body.style.height).toBe('5000px');

    // User scrolls the inner scroller down -> root follows.
    el.scrollTop = 1200;
    el.fire('scroll');
    expect(scrollTo).toHaveBeenLastCalledWith(0, 1200);
  });

  it('leaves a short transcript without a scrollable document', () => {
    const el = fakeScroller({ scrollHeight: 400, clientHeight: 800 });
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {});

    attachRootScrollMirror(el);
    expect(document.body.style.height).toBe('');
  });

  it('restores the document when detached', () => {
    const el = fakeScroller();
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});

    const detach = attachRootScrollMirror(el);
    expect(document.body.style.height).toBe('5000px');

    detach();
    expect(document.body.style.height).toBe('');
    expect(scrollTo).toHaveBeenLastCalledWith(0, 0);
  });
});
