/**
 * The last line between a render throw and a white screen.
 *
 * React unmounts the whole tree when a render throws with no boundary above it, which
 * turns one bad message into a blank tab with the only evidence in a console nobody
 * has open. This catches it, says so, and offers the two exits that always exist:
 * try rendering again, or reload the app.
 *
 * Except after an update. The consoles and the other views that are not on the first load
 * are files named for their build, so a tab from before the update asks for one that is
 * gone, and `lazy()` throws the rejection here. The same file is missing however often it
 * is asked for, so "Try again" is not offered, and the words are about the update
 * (`lib/staleBuild.ts`, which the failed import sets asking).
 */

import { Component, type ReactNode } from 'react';
import { reportClientError } from '../lib/clientErrors.ts';
import { reload, useStaleBuild } from '../lib/staleBuild.ts';

interface Props {
  children: ReactNode;
}

interface State {
  failed: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override componentDidCatch(error: unknown): void {
    console.error('render failed', error);
    // A render error stops here and never reaches `window`, so it is reported from here.
    reportClientError(error);
  }

  override render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return <Failed onRetry={() => this.setState({ failed: false })} />;
  }
}

function Failed({ onRetry }: { onRetry: () => void }) {
  const stale = useStaleBuild((s) => s.stale);
  return (
    <div className="auth">
      <div className="auth-card">
        <h1>{stale ? 'Blob was updated' : 'Something broke'}</h1>
        <p className="muted">
          {stale
            ? 'This tab still has the old version, which can’t open this page any more. Reload to get the new one.'
            : 'The view hit an error it couldn’t recover from.'}{' '}
          Your messages are safe on the server.
        </p>
        <div style={{ display: 'flex', gap: 8 }}>
          {!stale && (
            <button type="button" className="btn btn-primary" onClick={onRetry}>
              Try again
            </button>
          )}
          <button type="button" className={stale ? 'btn btn-primary' : 'btn'} onClick={reload}>
            Reload
          </button>
        </div>
      </div>
    </div>
  );
}
