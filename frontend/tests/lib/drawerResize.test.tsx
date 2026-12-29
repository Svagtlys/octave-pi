import { beforeEach, describe, expect, it } from 'vitest';
import '@testing-library/jest-dom/vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useDrawerResize } from '../../src/lib/drawerResize';

const KEY = 'octave.test-drawer-px';

function Harness({
  side,
  enabled = true,
}: {
  side: 'left' | 'right';
  enabled?: boolean;
}) {
  const r = useDrawerResize(KEY, side, 'test drawer', enabled);
  return (
    <div data-testid="panel" style={r.style}>
      <div data-testid="edge" {...r.handleProps} />
    </div>
  );
}

function panel() {
  return screen.getByTestId('panel');
}
function edge() {
  return screen.getByTestId('edge');
}
/** Dispatch a synthetic pointer move on window (jsdom: MouseEvent carries clientX). */
function dragTo(x: number) {
  act(() => {
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: x }));
  });
}
function release() {
  window.dispatchEvent(new MouseEvent('pointerup'));
}

beforeEach(() => {
  window.localStorage.clear();
});

describe('useDrawerResize (uiux §1.10)', () => {
  it('right drawer: drag sets width = viewport − x, clamped to the min', () => {
    render(<Harness side="right" />);
    fireEvent.pointerDown(edge());
    dragTo(900); // jsdom viewport is 1024 → 124px → clamps to 160
    expect(panel()).toHaveStyle({ width: '160px' });
    release();
    expect(window.localStorage.getItem(KEY)).toBe('160');
  });

  it('right drawer: drag within range keeps the exact width', () => {
    render(<Harness side="right" />);
    fireEvent.pointerDown(edge());
    dragTo(700); // 1024 − 700 = 324px
    expect(panel()).toHaveStyle({ width: '324px' });
    release();
    expect(window.localStorage.getItem(KEY)).toBe('324');
  });

  it('left drawer: drag sets width = x', () => {
    render(<Harness side="left" />);
    fireEvent.pointerDown(edge());
    dragTo(300);
    expect(panel()).toHaveStyle({ width: '300px' });
    release();
    expect(window.localStorage.getItem(KEY)).toBe('300');
  });

  it('restores a persisted width on mount', () => {
    window.localStorage.setItem(KEY, '288');
    render(<Harness side="right" />);
    expect(panel()).toHaveStyle({ width: '288px' });
  });

  it('arrow keys nudge (the arrow points where the handle moves)', () => {
    render(<Harness side="right" />);
    const h = edge();
    // baseline 240 + 16 (ArrowLeft widens a right drawer)
    fireEvent.keyDown(h, { key: 'ArrowLeft' });
    expect(panel()).toHaveStyle({ width: '256px' });
    fireEvent.keyDown(h, { key: 'ArrowRight' }); // 256 − 16
    expect(panel()).toHaveStyle({ width: '240px' });
    expect(window.localStorage.getItem(KEY)).toBe('240');
  });

  it('double-tap resets to the CSS default and clears storage', () => {
    window.localStorage.setItem(KEY, '300');
    render(<Harness side="right" />);
    fireEvent.doubleClick(edge());
    expect(panel()).not.toHaveStyle({ width: '300px' });
    expect(window.localStorage.getItem(KEY)).toBeNull();
  });

  it('docked mode (disabled): inert — no style, drag ignored', () => {
    window.localStorage.setItem(KEY, '300');
    render(<Harness side="right" enabled={false} />);
    expect(panel()).not.toHaveStyle({ width: '300px' });
    fireEvent.pointerDown(edge());
    dragTo(700);
    expect(panel()).not.toHaveStyle({ width: '324px' });
    release();
  });

  it('exposes a keyboard-focusable labelled separator in overlay mode', () => {
    render(<Harness side="right" />);
    const h = edge();
    expect(h).toHaveAttribute('role', 'separator');
    expect(h).toHaveAttribute('aria-orientation', 'vertical');
    expect(h).toHaveAttribute('aria-label', expect.stringContaining('drag to resize'));
    expect(h).toHaveAttribute('tabindex', '0');
  });
});
