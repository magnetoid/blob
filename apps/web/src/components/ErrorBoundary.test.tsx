// @vitest-environment happy-dom
/**
 * What a person is told when a view will not draw.
 *
 * Two failures land here and want different words. A render that threw may draw the next
 * time. A view that is not on the first load is a file, and when that file will not load —
 * a tab from before an update asks for one that is gone — `lazy()` keeps the failure, so
 * "Try again" draws the same card: a reload helps, or going somewhere else.
 */

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../lib/clientErrors.ts', () => ({ reportClientError: vi.fn() }));

import { installStaleBuildNotice, useStaleBuild } from '../lib/staleBuild.ts';
import { ErrorBoundary } from './ErrorBoundary.tsx';

const realLocation = window.location;
let failure: Error | null = null;
let stop = () => {};

function View() {
  if (failure) throw failure;
  return <p>the workspace</p>;
}

const draw = () =>
  render(
    <ErrorBoundary>
      <View />
    </ErrorBoundary>,
  );

/** The view's file would not load: Vite's helper says so with the error it then throws. */
function aMissingFile() {
  failure = new TypeError('Failed to fetch dynamically imported module: /assets/AdminConsole-x.js');
  window.dispatchEvent(Object.assign(new Event('vite:preloadError'), { payload: failure }));
}

const buttons = () => screen.getAllByRole('button').map((b) => b.textContent);

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  useStaleBuild.setState({ stale: false });
  failure = new TypeError('cannot read properties of undefined');
  stop = installStaleBuildNotice();
});

afterEach(() => {
  cleanup();
  stop();
  useStaleBuild.setState({ stale: false });
  Object.defineProperty(window, 'location', { value: realLocation, configurable: true });
  window.history.replaceState(null, '', '/');
  vi.restoreAllMocks();
});

describe('a view that will not draw', () => {
  it('says something broke, and tries again when asked', () => {
    draw();
    expect(screen.getByRole('heading', { name: 'Something broke' })).toBeTruthy();
    expect(buttons()).toEqual(['Try again', 'Reload']);

    failure = null;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByText('the workspace')).toBeTruthy();
  });

  // A tab can be out of date for days, and a crash in it is still a crash.
  it('does not blame the update for an ordinary crash in an old tab', () => {
    useStaleBuild.setState({ stale: true });
    draw();
    expect(screen.getByRole('heading', { name: 'Something broke' })).toBeTruthy();
    expect(buttons()).toEqual(['Try again', 'Reload']);
  });

  it('says Blob was updated when an update took the view’s file away', () => {
    const reload = vi.fn();
    Object.defineProperty(window, 'location', {
      value: { ...realLocation, reload },
      configurable: true,
    });
    aMissingFile();
    draw();
    // The failed import is what sets the question off, so the answer comes after the view.
    act(() => useStaleBuild.setState({ stale: true }));

    expect(screen.getByRole('heading', { name: 'Blob was updated' })).toBeTruthy();
    expect(buttons()).toEqual(['Reload', 'Back to workspace']);
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('says the page would not open when its file is missing and nothing was updated', () => {
    aMissingFile();
    draw();
    expect(screen.queryByRole('heading', { name: 'Blob was updated' })).toBeNull();
    expect(screen.getByText(/Couldn’t open this page/)).toBeTruthy();
    expect(buttons()).toEqual(['Reload', 'Back to workspace']);
  });

  // Somebody in a call, or offline, should not have to lose the page to leave the view.
  it('leads back to the workspace without a reload', () => {
    window.history.replaceState(null, '', '/admin/apps');
    aMissingFile();
    draw();
    failure = null;
    fireEvent.click(screen.getByRole('button', { name: 'Back to workspace' }));
    expect(window.location.pathname).toBe('/');
    expect(screen.getByText('the workspace')).toBeTruthy();
  });
});
