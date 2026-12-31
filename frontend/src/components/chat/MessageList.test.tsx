/**
 * §3.5 turn-structure contract (Momo 2027-01-04): a multi-tool turn reads
 * segment → tool card → segment, in stream order — the model's work is
 * readable, not hidden behind one blob plus anonymous pills.
 *
 * Covered here:
 * - segments and tool cards render interleaved by `seq` (new shape);
 * - old-shape sessions (one blob + adjacent tools) still render;
 * - status badges: done / error / "no result" for unpaired calls (§10.6 —
 *   an unpaired call must NOT read as an error).
 */
import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';

import { MessageList } from './MessageList';
import type { TranscriptMessage } from '../../lib/api/sessions';

function msg(
  seq: number,
  kind: string,
  extra: Partial<TranscriptMessage> = {},
): TranscriptMessage {
  return {
    seq,
    kind,
    author: kind === 'user_message' ? 'Momo' : 'Octave',
    content: null,
    timestamp: '2027-01-04T12:00:00Z',
    ...extra,
  };
}

describe('MessageList — §3.5 turn structure', () => {
  it('renders segments and tool cards interleaved in stream order (new shape)', () => {
    const messages = [
      msg(1, 'assistant_message', { content: 'Let me look at that file first.' }),
      msg(2, 'tool_call', { tool: 'read', call_id: 'c1', arguments: '{"path": "a.txt"}' }),
      msg(3, 'tool_result', { tool: 'read', call_id: 'c1', content: 'file body' }),
      msg(4, 'assistant_message', { content: 'It contains what you expected.' }),
    ];
    const { container } = render(<MessageList messages={messages} />);

    // DOM order: segment 1, then the tool card (name + done badge),
    // then the final segment.
    const joined = container.textContent ?? '';
    expect(joined.indexOf('Let me look at that file first.')).toBeLessThan(
      joined.indexOf('read'),
    );
    expect(joined.indexOf('read')).toBeLessThan(
      joined.indexOf('It contains what you expected.'),
    );
    expect(screen.getByText('done')).toBeTruthy();
  });

  it('renders the same card for old-shape sessions (blob + adjacent tools)', () => {
    const messages = [
      msg(1, 'assistant_message', { content: 'Hello world (whole turn blob).' }),
      msg(2, 'tool_call', { tool: 'bash', call_id: 'c9', arguments: '{"cmd": "ls"}' }),
      msg(3, 'tool_result', { tool: 'bash', call_id: 'c9', content: 'ok' }),
    ];
    render(<MessageList messages={messages} />);

    expect(screen.getByText(/Hello world/)).toBeTruthy();
    // bash card present with a done badge — old rows never crash the list.
    expect(screen.getAllByText('bash').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('done')).toBeTruthy();
  });

  it('marks failed calls error and unpaired calls "no result", not error (§10.6)', () => {
    const messages = [
      msg(1, 'assistant_message', { content: 'Trying two tools…' }),
      msg(2, 'tool_call', { tool: 'read', call_id: 'ok1', arguments: '{}' }),
      msg(3, 'tool_result', { tool: 'read', call_id: 'ok1', content: 'fine' }),
      msg(4, 'tool_call', { tool: 'bash', call_id: 'bad1', arguments: '{"cmd": "nope"}' }),
      msg(5, 'tool_result', {
        tool: 'bash',
        call_id: 'bad1',
        content: 'command not found',
        is_error: true,
      }),
      // Paired by call_id but the result row never landed in this page.
      msg(6, 'tool_call', { tool: 'fetch', call_id: 'lonely' }),
    ];
    render(<MessageList messages={messages} />);

    expect(screen.getByText('error')).toBeTruthy();
    expect(screen.getByText('no result')).toBeTruthy();
    // Exactly one error badge — the unpaired call must not add a second.
    expect(screen.getAllByText('error').length).toBe(1);
  });

  it('expands arguments and output on demand', () => {
    const messages = [
      msg(1, 'tool_call', { tool: 'read', call_id: 'c1', arguments: '{"path": "a.txt"}' }),
      msg(2, 'tool_result', { tool: 'read', call_id: 'c1', content: 'file body' }),
    ];
    const { container } = render(<MessageList messages={messages} />);

    const argsSummary = screen.getByText('Arguments');
    expect(argsSummary.closest('details')?.hasAttribute('open')).toBe(false);
    fireEvent.click(argsSummary);
    expect(argsSummary.closest('details')?.hasAttribute('open')).toBe(true);
    expect(container.textContent).toContain('"path": "a.txt"');

    const outputSummary = screen.getByText('Output');
    expect(outputSummary.closest('details')?.hasAttribute('open')).toBe(false);
    fireEvent.click(outputSummary);
    expect(outputSummary.closest('details')?.hasAttribute('open')).toBe(true);
    expect(container.textContent).toContain('file body');
  });

  it('keeps an orphan tool result visible (call row missing)', () => {
    const messages = [
      msg(1, 'tool_result', { tool: 'read', call_id: 'ghost', content: 'orphan output' }),
    ];
    render(<MessageList messages={messages} />);
    expect(screen.getByText('no result')).toBeTruthy();
    const outputSummary = screen.getByText('Output');
    fireEvent.click(outputSummary);
    expect(document.body.textContent).toContain('orphan output');
  });
});
