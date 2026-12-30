import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { act } from 'react';
import type { MutableRefObject } from 'react';
import SessionChatView from '../../src/views/SessionChatView';
import {
  useSessionSocket,
  type SocketFrame,
  type SocketStatus,
} from '../../src/lib/api/useSessionSocket';
import { fetchLatestMessages, fetchOlderMessages, fetchSessions } from '../../src/lib/api/sessions';
import { listAgents, type AgentDefinition } from '../../src/lib/api/agents';
import { setSessionAgent, setSessionPinned } from '../../src/lib/api/sessions';
import { ShellChromeProvider } from '../../src/components/layout/ShellChrome';
import { ApiError } from '../../src/lib/api/client';

vi.mock('../../src/lib/api/sessions', () => ({
  fetchLatestMessages: vi.fn(),
  fetchOlderMessages: vi.fn(),
  // The conversations panel (issue #46) mounts with the view; an empty list
  // keeps it inert for these transcript-focused tests.
  fetchSessions: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 }),
  createSession: vi.fn(),
  deleteSession: vi.fn(),
  callSessionTool: vi.fn(),
  setSessionRuntimeHost: vi.fn().mockResolvedValue(undefined),
  updateSession: vi.fn().mockResolvedValue(undefined),
  setSessionAgent: vi.fn().mockResolvedValue(undefined),
  setSessionPinned: vi.fn().mockResolvedValue(undefined),
}));

vi.mock('../../src/lib/api/agents', () => ({
  listAgents: vi.fn().mockResolvedValue([]),
}));

// CollabStyleModal (mounted once a summary exists) loads on open; keep its
// real COLLAB_AREAS/COLLAB_LEVELS constants, stub only the network calls.
vi.mock('../../src/lib/api/profiles', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../src/lib/api/profiles')>();
  return {
    ...actual,
    fetchCollabProfile: vi.fn().mockResolvedValue(null),
    putCollabProfile: vi.fn().mockResolvedValue(null),
  };
});

vi.mock('../../src/lib/api/devices', () => ({
  fetchDevices: vi.fn().mockResolvedValue([]),
}));

vi.mock('../../src/lib/auth/useAuth', () => ({
  useAuth: () => ({
    user: null,
    status: 'loading',
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

// The composer's !tool autocomplete needs the fleet snapshot (issue #113).

vi.mock('../../src/lib/api/useSessionSocket', () => ({
  useSessionSocket: vi.fn(),
}));

// The view navigates on panel interactions; no router is mounted here.
vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => vi.fn(),
}));

const sendUserMessage = vi.fn();
let frameSink: ((frame: SocketFrame) => void) | null = null;
let socketStatus: SocketStatus = 'open';

function pushFrame(frame: SocketFrame) {
  act(() => {
    frameSink?.(frame);
  });
}

function eventFrame(overrides: Partial<SocketFrame> = {}): SocketFrame {
  return {
    type: 'event',
    session_id: 's_1',
    seq: 4,
    kind: 'user_message',
    author: 'Alice',
    content: 'Echoed message',
    ...overrides,
  } as SocketFrame;
}

const latestPage = {
  items: [
    {
      seq: 2,
      kind: 'user_message',
      author: 'Alice',
      content: 'Hello there',
      timestamp: '2026-11-22T14:02:00Z',
    },
    {
      seq: 3,
      kind: 'assistant_message',
      author: 'Octave',
      content: 'Hi Alice!',
      timestamp: '2026-11-22T14:02:05Z',
    },
  ],
  next_cursor: null,
  prev_cursor: 2,
};


beforeEach(() => {
  vi.mocked(fetchLatestMessages).mockReset();
  vi.mocked(fetchOlderMessages).mockReset();
  frameSink = null;
  socketStatus = 'open';
  sendUserMessage.mockReset();
  vi.mocked(useSessionSocket).mockImplementation(
    (_sid, sinkRef: MutableRefObject<((frame: SocketFrame) => void) | null>) => {
      frameSink = sinkRef.current;
      return { status: socketStatus, sendUserMessage };
    }
  );
});

describe('SessionChatView', () => {
  it('shows a loading state before the first page resolves', () => {
    vi.mocked(fetchLatestMessages).mockReturnValue(new Promise(() => {}));
    render(<SessionChatView sessionId="s_1" />);
    // The conversations panel contributes its own role="status"; find the
    // transcript loader among them.
    const statuses = screen.getAllByRole('status');
    expect(statuses.some((el) => el.textContent?.includes('Loading transcript'))).toBe(true);
  });

  it('opens at the newest page', async () => {
    vi.mocked(fetchLatestMessages).mockResolvedValue(latestPage);
    render(<SessionChatView sessionId="s_1" />);
    expect(await screen.findByText('Hello there')).toBeDefined();
    expect(screen.getByText('Hi Alice!')).toBeDefined();
    expect(fetchLatestMessages).toHaveBeenCalledWith('s_1');
  });

  it('renders the empty state for a message-less session', async () => {
    vi.mocked(fetchLatestMessages).mockResolvedValue({
      items: [],
      next_cursor: null,
      prev_cursor: null,
    });
    render(<SessionChatView sessionId="s_1" />);
    expect(await screen.findByText(/No messages yet/)).toBeDefined();
  });

  it('shows a not-found error for 404', async () => {
    vi.mocked(fetchLatestMessages).mockRejectedValue(new ApiError(404, 'Session not found'));
    render(<SessionChatView sessionId="s_ghost" />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain("doesn't exist");
  });

  it('shows a forbidden error for 403', async () => {
    vi.mocked(fetchLatestMessages).mockRejectedValue(new ApiError(403, 'Not a member'));
    render(<SessionChatView sessionId="s_1" />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('access');
  });

  it('shows a network error and retries successfully', async () => {
    vi.mocked(fetchLatestMessages)
      .mockRejectedValueOnce(new TypeError('fetch failed'))
      .mockResolvedValueOnce(latestPage);
    render(<SessionChatView sessionId="s_1" />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('reach the server');

    fireEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByText('Hello there')).toBeDefined();
  });

  it('prepends older messages via the load-older button', async () => {
    vi.mocked(fetchLatestMessages).mockResolvedValue(latestPage);
    vi.mocked(fetchOlderMessages).mockResolvedValue({
      items: [
        {
          seq: 1,
          kind: 'user_message',
          author: 'Alice',
          content: 'An older message',
          timestamp: '2026-11-22T13:55:00Z',
        },
      ],
      next_cursor: null,
      prev_cursor: null,
    });
    render(<SessionChatView sessionId="s_1" />);
    await screen.findByText('Hello there');

    fireEvent.click(screen.getByRole('button', { name: /load older messages/i }));
    expect(await screen.findByText('An older message')).toBeDefined();
    expect(fetchOlderMessages).toHaveBeenCalledWith('s_1', 2);

    // Older messages appear above the current window.
    const items = screen.getByRole('list').children;
    expect(items[0].textContent).toContain('An older message');
    expect(items[items.length - 1].textContent).toContain('Hi Alice!');

    // Cursor exhausted: the button disappears.
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /load older messages/i })).toBeNull()
    );
  });

  it('reloads when the sessionId prop changes', async () => {
    vi.mocked(fetchLatestMessages).mockResolvedValue(latestPage);
    const { rerender } = render(<SessionChatView sessionId="s_1" />);
    await screen.findByText('Hello there');

    vi.mocked(fetchLatestMessages).mockResolvedValue({
      items: [
        {
          seq: 9,
          kind: 'user_message',
          author: 'Bob',
          content: 'Different session',
          timestamp: '2026-11-22T15:00:00Z',
        },
      ],
      next_cursor: null,
      prev_cursor: null,
    });
    rerender(<SessionChatView sessionId="s_2" />);

    expect(await screen.findByText('Different session')).toBeDefined();
    expect(screen.queryByText('Hello there')).toBeNull();
    expect(fetchLatestMessages).toHaveBeenLastCalledWith('s_2');
  });
});

describe('This page sheet (uiux §1.2)', () => {
  const summary = {
    id: 's_1',
    title: 'Test page',
    created_at: '2026-12-01T10:00:00Z',
    last_activity: '2026-12-01T10:00:00Z',
    last_message: null,
    pinned: false,
  };

  function renderPage() {
    return render(
      <ShellChromeProvider>
        <SessionChatView sessionId="s_1" />
      </ShellChromeProvider>,
    );
  }

  async function openSheet() {
    fireEvent.click(screen.getByRole('button', { name: 'This page settings' }));
    return screen.findByRole('dialog', { name: 'This page' });
  }

  beforeEach(() => {
    vi.mocked(fetchLatestMessages).mockResolvedValue(latestPage);
    vi.mocked(fetchSessions).mockResolvedValue({ items: [summary], total: 1, limit: 50, offset: 0 });
    vi.mocked(listAgents).mockResolvedValue([{ id: 'a_1', name: 'Scout' } as AgentDefinition]);
    vi.mocked(setSessionAgent).mockReset().mockResolvedValue(undefined);
    vi.mocked(setSessionPinned).mockReset().mockResolvedValue(undefined);
  });

  it('collapses the header into one ⋯ that opens a sheet with all four rows', async () => {
    renderPage();
    await screen.findByText('Hello there');

    await openSheet();
    // Every header control has a home in the sheet.
    expect(screen.getByRole('button', { name: 'Pin page' })).toBeDefined();
    expect(screen.getByRole('button', { name: /edit style/i })).toBeDefined();
    expect(screen.getByLabelText('Persona')).toBeDefined();
    expect(screen.getByText('Focus mode')).toBeDefined();
  });

  it('toggles the pin from the sheet', async () => {
    renderPage();
    await screen.findByText('Hello there');
    await openSheet();

    fireEvent.click(screen.getByRole('button', { name: 'Pin page' }));
    await waitFor(() => expect(setSessionPinned).toHaveBeenCalledWith('s_1', true));
  });

  it('changes the persona from the sheet', async () => {
    renderPage();
    await screen.findByText('Hello there');
    await openSheet();

    fireEvent.change(screen.getByLabelText('Persona'), { target: { value: 'a_1' } });
    await waitFor(() => expect(setSessionAgent).toHaveBeenCalledWith('s_1', 'a_1'));
  });

  it('toggles focus mode from the sheet (user always wins)', async () => {
    renderPage();
    await screen.findByText('Hello there');
    await openSheet();

    fireEvent.click(screen.getByRole('button', { name: 'Off' }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /on — esc to leave/i })).toBeDefined(),
    );
  });

  it('jumps from the sheet into the style editor', async () => {
    renderPage();
    await screen.findByText('Hello there');
    await openSheet();

    fireEvent.click(screen.getByRole('button', { name: /edit style/i }));
    expect(await screen.findByRole('dialog', { name: 'Working style' })).toBeDefined();
  });
});


describe('reopen scroll + transcript top button', () => {
  // jsdom has no layout: fake a tall transcript and track scrollTop writes,
  // so we can assert what the view did with the scroller. The scroller only
  // mounts once the transcript is ready, so attach after first paint.
  function tallScroller(container: HTMLElement) {
    const el = container.querySelector('[class*="scrollRegion"]') as HTMLDivElement | null;
    if (!el) throw new Error('scroller not found');
    let top = 0;
    const writes: number[] = [];
    Object.defineProperty(el, 'clientHeight', { configurable: true, value: 600 });
    Object.defineProperty(el, 'scrollHeight', { configurable: true, value: 2000 });
    Object.defineProperty(el, 'scrollTop', {
      configurable: true,
      get: () => top,
      set: (v: number) => {
        top = v;
        writes.push(v);
      },
    });
    return { el, writes };
  }

  function renderReady() {
    vi.mocked(fetchLatestMessages).mockResolvedValue(latestPage);
    const view = render(<SessionChatView sessionId="s_1" />);
    return view;
  }

  it('re-pins to the newest message when the tab regains visibility', async () => {
    const { container } = renderReady();
    await screen.findByText('Hi Alice!');
    const { writes } = tallScroller(container);

    // Phone/bfcache case: the tab comes back; while following, land on newest.
    document.dispatchEvent(new Event('visibilitychange'));
    expect(writes.at(-1)).toBe(2000); // == scrollHeight
  });

  it('offers the top button while reading, and re-pins on tab refocus', async () => {
    const { container } = renderReady();
    await screen.findByText('Hi Alice!');
    const { el, writes } = tallScroller(container);

    // Read history: scroll up.
    el.scrollTop = 0;
    el.dispatchEvent(new Event('scroll'));
    expect(
      await screen.findByRole('button', { name: 'Jump to the top of the current message' }),
    ).toBeDefined();

    // Back to the bottom (following again), then leave and return to the tab.
    el.scrollTop = 2000;
    el.dispatchEvent(new Event('scroll'));
    const before = writes.length;
    document.dispatchEvent(new Event('visibilitychange'));
    expect(writes.length).toBeGreaterThan(before);
    expect(writes.at(-1)).toBe(2000); // re-snapped to the newest message
  });

  it('"top" button jumps to the start of the message being read', async () => {
    const { container } = renderReady();
    await screen.findByText('Hi Alice!');
    const { el } = tallScroller(container);

    // Fake row positions in content coordinates: message A starts at 1000,
    // message B (the long one being read) at 1400. Viewport (600px) sits at
    // scrollTop 1200, so its centre line (1500) falls inside message B.
    const rows = Array.from(el.querySelectorAll('[data-seq]')) as HTMLElement[];
    expect(rows).toHaveLength(2);
    [1000, 1400].forEach((contentTop, i) => {
      Object.defineProperty(rows[i], 'getBoundingClientRect', {
        value: () => ({ top: contentTop - el.scrollTop }),
        configurable: true,
      });
    });

    el.scrollTop = 1200;
    el.dispatchEvent(new Event('scroll'));
    const scrolls: Array<Record<string, unknown>> = [];
    (el as unknown as { scrollTo: (o: object) => void }).scrollTo = (o) => scrolls.push(o);
    fireEvent.click(
      await screen.findByRole('button', { name: 'Jump to the top of the current message' }),
    );
    // Top of message B (1400) with an 8px breathing gap — NOT the chat top.
    expect(scrolls).toEqual([{ top: 1392, behavior: 'smooth' }]);
  });
});
