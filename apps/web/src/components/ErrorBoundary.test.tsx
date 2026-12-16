// @vitest-environment happy-dom
/**
 * What a person is told when a view will not draw.
 *
 * The case worth telling apart is an update: a page that is not on the first load is a file
 * named for its build, so a tab from before the update asks for one that is gone, and the
 * rejected import lands here. "Try again" asks for the same missing file; only a reload
 * helps, and "Something broke" says neither.
 */

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../lib/clientErrors.ts', () => ({ reportClientError: vi.fn() }));

import { useStaleBuild } from '../lib/staleBuild.ts';
import { ErrorBoundary } from './ErrorBoundary.tsx';

const realLocation = window.location;

function Broken(): never {
  throw new TypeError('Failed to fetch dynamically imported module: /assets/AdminConsole-x.js');
}

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  useStaleBuild.setState({ stale: false });
});

afterEach(() => {
  cleanup();
  useStaleBuild.setState({ stale: false });
  Object.defineProperty(window, 'location', { value: realLocation, configurable: true });
  vi.restoreAllMocks();
});

describe('a view that will not draw', () => {
  it('says something broke, and offers another go', () => {
    render(
      <ErrorBoundary>
        <Broken />
      </ErrorBoundary>,
    );

    expect(screen.getByRole('heading', { name: 'Something broke' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy();
  });

  it('says Blob was updated once that is known, and offers only the reload', () => {
    const reload = vi.fn();
    Object.defineProperty(window, 'location', {
      value: { ...realLocation, reload },
      configurable: true,
    });
    render(
      <ErrorBoundary>
        <Broken />
      </ErrorBoundary>,
    );
    // The failed import is what sets the question off, so the answer comes after the view.
    act(() => useStaleBuild.setState({ stale: true }));

    expect(screen.getByRole('heading', { name: 'Blob was updated' })).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Something broke' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }));
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
