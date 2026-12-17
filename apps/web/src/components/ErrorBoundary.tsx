/**
 * The last line between a render throw and a white screen.
 *
 * React unmounts the whole tree when a render throws with no boundary above it, which
 * turns one bad message into a blank tab with the only evidence in a console nobody
 * has open. This catches it, says so, and offers the two exits that always exist:
 * try rendering again, or reload the app.
 *
 * A view whose file would not load is the other thing that lands here. The consoles and the
 * rest of what is not on the first load are files named for their build, so a tab from
 * before an update asks for one that is gone (`lib/staleBuild.ts`). `lazy()` keeps that
 * failure, so trying again would draw this same card: the exits are the reload, which is
 * also what brings the new version, and the workspace, which needs no file and costs
 * neither a call nor, offline, the page.
 */

import { Component, type ReactNode } from 'react';
import { reportClientError } from '../lib/clientErrors.ts';
import { failureMessage } from '../lib/lazyModule.ts';
import { navigate } from '../lib/router.ts';
import { isMissingChunk, reload, useStaleBuild } from '../lib/staleBuild.ts';

interface Props {
  children: ReactNode;
}

interface State {
  failed: boolean;
  /** Whether what failed was the view's file rather than the view. */
  missing: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  override state: State = { failed: false, missing: false };

  static getDerivedStateFromError(error: unknown): State {
    return { failed: true, missing: isMissingChunk(error) };
  }

  override componentDidCatch(error: unknown): void {
    console.error('render failed', error);
    // A render error stops here and never reaches `window`, so it is reported from here.
    reportClientError(error);
  }

  override render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    const again = () => this.setState({ failed: false, missing: false });
    return this.state.missing ? <Missing onLeave={again} /> : <Crashed onRetry={again} />;
  }
}

function Crashed({ onRetry }: { onRetry: () => void }) {
  return (
    <Card title="Something broke" text="The view hit an error it couldn’t recover from.">
      <button type="button" className="btn btn-primary" onClick={onRetry}>
        Try again
      </button>
      <button type="button" className="btn" onClick={reload}>
        Reload
      </button>
    </Card>
  );
}

function Missing({ onLeave }: { onLeave: () => void }) {
  const stale = useStaleBuild((s) => s.stale);
  return (
    <Card
      title={stale ? 'Blob was updated' : 'Something broke'}
      text={
        stale
          ? 'This tab still has the old version, which can’t open this page any more. Reload to get the new one.'
          : failureMessage('this page')
      }
    >
      <button type="button" className="btn btn-primary" onClick={reload}>
        Reload
      </button>
      <button
        type="button"
        className="btn"
        onClick={() => {
          navigate('/');
          onLeave();
        }}
      >
        Back to workspace
      </button>
    </Card>
  );
}

function Card({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-card">
        <h1>{title}</h1>
        <p className="muted">{text} Your messages are safe on the server.</p>
        <div style={{ display: 'flex', gap: 8 }}>{children}</div>
      </div>
    </div>
  );
}
