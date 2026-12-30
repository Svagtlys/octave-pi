import { useCallback, useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  createMargin,
  deleteMargin,
  fetchMargins,
  type MarginNoteT,
} from '../../lib/api/margins';
import { useShellChrome } from '../layout/ShellChrome';
import { useMedia } from '../../lib/useMedia';
import { useDrawerResize } from '../../lib/drawerResize';
import { useDrawerPull } from '../../lib/drawerPull';
import { PencilIcon } from '../ui/icons';
import styles from './MarginNotesPanel.module.css';

/**
 * The reading margin for one page (D5). Mounted by the AppShell on every
 * route at the dock breakpoint: with a session it holds that page's
 * notes; without one it reads as the empty column it is (the desk keeps
 * its shape). Cite state lives in the shell so the chat composer's ref
 * tray and this panel agree.
 */
export default function MarginNotesPanel({
  sessionId,
  open,
  onClose,
  onToggle,
  setOpen,
}: {
  sessionId: string | null;
  /** Drawer state below the docking breakpoint (ignored when docked). */
  open: boolean;
  onClose: () => void;
  /** The pull-out tab toggles the drawer from either state. */
  onToggle: () => void;
  /** Set an explicit open/closed state (pull gesture commits). */
  setOpen: (open: boolean) => void;
}) {
  const { cited, toggleCite, marginVersion, requestJump } = useShellChrome();
  // uiux §1.10 — squeeze the drawer from its inner edge (left side) rather
  // than only open/closed; width persists per device.
  const overlay = useMedia('(max-width: 1459px)');
  const resize = useDrawerResize(
    'octave.margin-drawer-px',
    'left',
    'margin notes drawer',
    overlay,
  );
  // Pull the tab to open/close: the drawer follows the finger, snaps on
  // release (Momo 2026-12-29). Taps still fall through to the tab's onClick.
  const unitRef = useRef<HTMLDivElement>(null);
  const pull = useDrawerPull({
    side: 'left',
    enabled: overlay,
    isOpen: open,
    setOpen,
    unitRef,
  });
  const [notes, setNotes] = useState<MarginNoteT[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!sessionId) {
      setNotes([]);
      return;
    }
    fetchMargins(sessionId).then(setNotes).catch(() => setNotes([]));
  }, [sessionId]);

  useEffect(() => {
    setNotes([]);
    load();
  }, [load, marginVersion]);

  const add = () => {
    const text = draft.trim();
    if (!text || busy || !sessionId) return;
    setBusy(true);
    createMargin(sessionId, text)
      .then((row) => {
        setNotes((prev) => [...prev, row]);
        setDraft('');
      })
      .catch(() => undefined)
      .finally(() => setBusy(false));
  };

  const citedIds = new Set(cited.map((r) => r.id));

  // Not a page (ToC, notebook, appendix…): the column stands empty —
  // furniture, not decoration. No header, no hints.
  if (!sessionId) {
    return (
      <div className={styles.unit} aria-hidden="true">
        <aside className={styles.panel} />
      </div>
    );
  }

  return (
    /* Drawer + pull-out tab are one sliding unit: the tab sits at the
       unit's leading edge, so it rides the drawer across the screen
       instead of covering its content (Momo 2026-12-29). */
    <div ref={unitRef} className={`${styles.unit} ${open ? styles.unitOpen : ''}`}>
      <button
        type="button"
        className={styles.edgeTab}
        aria-label={open ? 'Close margin drawer' : 'Open margin drawer'}
        aria-expanded={open}
        title={open ? 'Close the margin drawer' : 'Open the margin drawer'}
        onClick={onToggle}
        onPointerDown={pull.onPointerDown}
      >
        <PencilIcon /> margin
      </button>
    <aside
      className={styles.panel}
      aria-label="Page margin"
      style={resize.style}
    >
      {overlay && <div {...resize.handleProps} className={styles.resizeEdge} />}
      <div className={styles.sect}>
        Margin{' '}
        <button
          type="button"
          className={`${styles.delBtn} ${styles.drawerClose}`}
          onClick={onClose}
          aria-label="Close margin"
        >
          ✕
        </button>
      </div>

      <div className={styles.body}>
        {notes.length === 0 && (
          <p className={styles.empty}>
            Pin answers you keep needing — hover a response.
          </p>
        )}

        {notes.map((n) => (
            <div
              key={n.id}
              className={`${styles.note} ${n.kind === 'pin' ? styles.notePin : ''}`}
            >
              {/* Note body is markdown — same safe defaults as the chat
                  transcript (raw HTML escaped, links open in a new tab). */}
              <div className={styles.md}>
                <Markdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    a: ({ children, ...rest }) => (
                      <a {...rest} target="_blank" rel="noreferrer">
                        {children}
                      </a>
                    ),
                  }}
                >
                  {n.body}
                </Markdown>
              </div>
              <div className={styles.noteMeta}>
                <span>{n.kind === 'pin' ? '📌 pinned' : '✎ note'}</span>
                <button
                  type="button"
                  className={`${styles.citeBtn} ${citedIds.has(n.id) ? styles.cited : ''}`}
                  aria-pressed={citedIds.has(n.id)}
                  onClick={() => toggleCite(n)}
                >
                  {citedIds.has(n.id) ? '✓ citing' : 'cite →'}
                </button>
                {n.kind === 'pin' && n.source_seq != null && (
                  <button
                    type="button"
                    className={styles.citeBtn}
                    title="Jump to the message this was pinned from"
                    onClick={() => {
                      requestJump(n.source_seq as number);
                      if (open) onClose();
                    }}
                  >
                    ↖ jump
                  </button>
                )}
                <button
                  type="button"
                  className={styles.delBtn}
                  aria-label="Delete note"
                  onClick={() => {
                    setNotes((prev) => prev.filter((x) => x.id !== n.id));
                    void deleteMargin(sessionId, n.id).catch(load);
                  }}
                >
                  ✕
                </button>
              </div>
            </div>
          ))}
      </div>

          <div className={styles.addRow}>
            <input
              className={styles.addInput}
              value={draft}
              placeholder="jot in the margin"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') add();
              }}
            />
            <button
              type="button"
              className={styles.addBtn}
              onClick={add}
              disabled={busy || !draft.trim()}
            >
              +
            </button>
          </div>
    </aside>
    </div>
  );
}
