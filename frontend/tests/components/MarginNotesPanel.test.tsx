import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import MarginNotesPanel from '../../src/components/chat/MarginNotesPanel';
import * as marginsApi from '../../src/lib/api/margins';
import type { MarginNoteT } from '../../src/lib/api/margins';
import { ShellChromeProvider } from '../../src/components/layout/ShellChrome';

vi.mock('../../src/lib/api/margins', () => ({
  fetchMargins: vi.fn(),
  createMargin: vi.fn(),
  deleteMargin: vi.fn(),
}));

const note = (
  id: string,
  body: string,
  kind: 'note' | 'pin' = 'note',
  source_seq: number | null = null,
): MarginNoteT => ({
  id,
  kind,
  body,
  source_seq,
  created_at: '2026-12-28T10:00:00Z',
});

function renderPanel(onClose = vi.fn(), open = true) {
  return render(
    <ShellChromeProvider>
      <MarginNotesPanel sessionId="s_1" open={open} onClose={onClose} onToggle={vi.fn()} />
    </ShellChromeProvider>,
  );
}

describe('MarginNotesPanel', () => {
  beforeEach(() => {
    vi.mocked(marginsApi.fetchMargins)
      .mockReset()
      .mockResolvedValue([note('n1', 'Note one'), note('n2', 'Note two', 'pin', 7)]);
    vi.mocked(marginsApi.createMargin).mockReset();
    vi.mocked(marginsApi.deleteMargin).mockReset().mockResolvedValue(undefined);
  });

  it('renders notes, the pinned dismiss and the jot composer together', async () => {
    renderPanel();
    expect(await screen.findByText('Note one')).toBeDefined();
    expect(screen.getByText('Note two')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Close margin' })).toBeDefined();
    expect(screen.getByPlaceholderText('jot in the margin')).toBeDefined();
  });

  it('dismiss closes the drawer via onClose', async () => {
    const onClose = vi.fn();
    renderPanel(onClose);
    await screen.findByText('Note one');
    fireEvent.click(screen.getByRole('button', { name: 'Close margin' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('jots a new note into the list', async () => {
    vi.mocked(marginsApi.createMargin).mockResolvedValue(note('n3', 'Fresh note'));
    renderPanel();
    await screen.findByText('Note one');

    fireEvent.change(screen.getByPlaceholderText('jot in the margin'), {
      target: { value: 'Fresh note' },
    });
    fireEvent.click(screen.getByRole('button', { name: '+' }));

    expect(await screen.findByText('Fresh note')).toBeDefined();
    expect(marginsApi.createMargin).toHaveBeenCalledWith('s_1', 'Fresh note');
  });

  it('deletes a note and calls the API', async () => {
    renderPanel();
    await screen.findByText('Note one');

    const deletes = screen.getAllByRole('button', { name: 'Delete note' });
    fireEvent.click(deletes[1]); // "Note two"

    expect(marginsApi.deleteMargin).toHaveBeenCalledWith('s_1', 'n2');
  });
});
