import { useRef } from 'react';
import { DotsIcon, XIcon } from '../ui/icons';
import { useConversations } from '../../lib/api/useConversations';
import { useShellChrome } from '../layout/ShellChrome';
import { useMedia } from '../../lib/useMedia';
import { useDrawerResize } from '../../lib/drawerResize';
import { useDrawerPull } from '../../lib/drawerPull';
import { usePageInference } from '../../hooks/usePageInference';
import LedgerStrip from './LedgerStrip';
import styles from './ContextDock.module.css';

/**
 * Context dock for one page (D5): live status of this run, where it runs,
 * and what it touches. Mounted by the AppShell for chat routes only; the
 * running/connected state is published by SessionChatView through the
 * shell context (the dock outlives nothing it can see on its own).
 * Related-pages will land here when recall is real — honest empty state.
 */
export default function ContextDock({
  sessionId,
  open,
  onClose,
  onToggle,
  setOpen,
}: {
  sessionId: string;
  /** Drawer state below the dock breakpoint (ignored when docked). */
  open: boolean;
  onClose: () => void;
  /** The pull-out tab toggles the drawer from either state. */
  onToggle: () => void;
  /** Set an explicit open/closed state (pull gesture commits). */
  setOpen: (open: boolean) => void;
}) {
  const { pageRun } = useShellChrome();
  // uiux §1.10 — in overlay (phone) mode the drawer can be squeezed from
  // its inner edge instead of only covering the screen or hiding it.
  const overlay = useMedia('(max-width: 1459px)');
  const resize = useDrawerResize(
    'octave.dock-drawer-px',
    'right',
    'page context drawer',
    overlay,
  );
  // Pull the tab to open/close (Momo 2026-12-29); taps fall through to onClick.
  const unitRef = useRef<HTMLDivElement>(null);
  const pull = useDrawerPull({
    side: 'right',
    enabled: overlay,
    isOpen: open,
    setOpen,
    unitRef,
  });
  const conversations = useConversations();
  const session = conversations.sessions.find((c) => c.id === sessionId);
  const [running, connected] = pageRun;
  // §12.1 — this page's inference state (was the separate Lemonade box).
  const inference = usePageInference(running, connected);

  return (
    /* Drawer + pull-out tab are one sliding unit: the tab sits at the
       unit's leading edge, so it rides the drawer across the screen
       instead of covering its content (Momo 2026-12-29). */
    <div ref={unitRef} className={`${styles.unit} ${open ? styles.unitOpen : ''}`}>
      <button
        type="button"
        className={styles.edgeTab}
        aria-label={open ? 'Close page context drawer' : 'Open page context drawer'}
        aria-expanded={open}
        title={open ? 'Close the page-context drawer' : 'Open the page-context drawer'}
        onClick={onToggle}
        onPointerDown={pull.onPointerDown}
      >
        <DotsIcon /> page
      </button>
    <aside
      className={styles.panel}
      aria-label="Page context"
      style={resize.style}
    >
      {overlay && <div {...resize.handleProps} className={styles.resizeEdge} />}
      <div className={styles.sect}>
        This page{' '}
        <button
          type="button"
          className={`${styles.closeBtn} ${styles.drawerClose}`}
          onClick={onClose}
          aria-label="Close context"
        >
          <XIcon />
        </button>
      </div>

      <div className={styles.body}>
      <div className={styles.card}>
        <div className={styles.kv}>
          <span className={styles.kvK}>state</span>
          <span className={running ? styles.stateLive : undefined}>
            {!connected ? 'reconnecting…' : inference.state}
          </span>
        </div>
        <div className={styles.kv}>
          <span className={styles.kvK}>detail</span>
          <span>{inference.detail}</span>
        </div>
        <div className={styles.kv}>
          <span className={styles.kvK}>runs on</span>
          <span>{session?.runtime_host ?? 'this server'}</span>
        </div>
        <div className={styles.kv}>
          <span className={styles.kvK}>last activity</span>
          <span>{session ? new Date(session.last_activity).toLocaleString() : '—'}</span>
        </div>
      </div>

      <LedgerStrip sessionId={sessionId} />

      <div>
        <div className={styles.sect}>Related</div>
        <p className={styles.empty}>
          Nothing linked yet — when recall is real, related pages surface here.
        </p>
      </div>
      </div>
    </aside>
    </div>
  );
}
