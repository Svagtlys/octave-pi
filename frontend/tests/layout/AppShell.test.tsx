import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import AppShell from '../../src/components/layout/AppShell';
import { ShellChromeProvider } from '../../src/components/layout/ShellChrome';

const captured: Record<string, unknown> = {};

vi.mock('@tanstack/react-router', () => ({
  Outlet: () => null,
  useRouterState: ({ select }: { select: (s: { location: { pathname: string } }) => unknown }) =>
    select({ location: { pathname: '/sessions/s_1' } }),
}));

// Peripheral furniture is irrelevant to the drawer wiring — keep it inert.
vi.mock('../../src/components/layout/RibbonRail', () => ({ default: () => null }));
vi.mock('../../src/components/layout/SideRail', () => ({ default: () => null }));
vi.mock('../../src/components/layout/SpineNav', () => ({ default: () => null }));
vi.mock('../../src/components/layout/StickiesLayer', () => ({ default: () => null }));
vi.mock('../../src/components/layout/TopBar', () => ({ default: () => null }));

// The two drawers: record the props they receive so we can assert the
// edge tabs drive their open state (open AND close — uiux §1.7).
vi.mock('../../src/components/chat/MarginNotesPanel', () => ({
  default: (props: { open?: boolean }) => {
    captured.margin = props;
    return null;
  },
}));
vi.mock('../../src/components/chat/ContextDock', () => ({
  default: (props: { open?: boolean }) => {
    captured.dock = props;
    return null;
  },
}));

function renderShell() {
  captured.margin = undefined;
  captured.dock = undefined;
  return render(
    <ShellChromeProvider>
      <AppShell />
    </ShellChromeProvider>,
  );
}

describe('AppShell edge tabs — side pull-out as drawer toggle (uiux §1.7)', () => {
  beforeEach(() => {
    captured.margin = undefined;
    captured.dock = undefined;
  });

  it('opens and closes the margin drawer from its side pull-out', () => {
    renderShell();
    expect(captured.margin?.open).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: 'Open margin' }));
    expect(captured.margin?.open).toBe(true);

    // The pull-out stays available while the drawer is open — tapping it
    // again closes (re-labeled to "Close").
    fireEvent.click(screen.getByRole('button', { name: 'Close margin' }));
    expect(captured.margin?.open).toBe(false);
  });

  it('opens and closes the page-context drawer from its side pull-out', () => {
    renderShell();
    expect(captured.dock?.open).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: 'Open page context' }));
    expect(captured.dock?.open).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Close page context' }));
    expect(captured.dock?.open).toBe(false);
  });
});
