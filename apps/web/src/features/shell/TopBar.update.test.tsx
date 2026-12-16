// @vitest-environment happy-dom
/**
 * "Reload to update", in the corner until it is pressed.
 *
 * The notice that Blob was updated leaves after a few seconds, as every notice does, and a
 * tab is updated mostly while nobody is looking at it. This is what is still there when
 * they come back — in the bar, because the bar is on every signed-in page and covers
 * nothing, where a notice that stayed would sit on the message box.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { SidebarProvider } from '../../components/ui/sidebar.tsx';
import { useStaleBuild } from '../../lib/staleBuild.ts';
import { useStore } from '../../lib/store.ts';
import { TopBar } from './TopBar.tsx';

vi.mock('./WorkspaceSwitcher.tsx', () => ({
  WorkspaceSwitcher: ({ name }: { name: string }) => <div>{name}</div>,
}));

const BARS = [
  ['the chat', true],
  ['a console', false],
] as const;

function draw(minimal: boolean) {
  useStore.setState({
    workspaceName: 'Imba',
    currentUser: { id: 'u1', displayName: 'Ana', role: 'member' },
    status: 'online',
  } as never);
  render(
    <SidebarProvider>
      <TopBar onFeedback={vi.fn()} view="messages" minimal={minimal} />
    </SidebarProvider>,
  );
}

const button = () => screen.queryByRole('button', { name: 'Reload to update' });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  act(() => useStaleBuild.setState({ stale: false }));
});

describe.each(BARS)('the bar over %s', (_name, minimal) => {
  it('offers the reload once the page is out of date, and not before', () => {
    draw(minimal);
    expect(button()).toBeNull();
    act(() => useStaleBuild.setState({ stale: true }));
    expect(button()).toBeTruthy();
  });

  it('reloads the page', () => {
    const reload = vi.spyOn(window.location, 'reload').mockImplementation(() => {});
    draw(minimal);
    act(() => useStaleBuild.setState({ stale: true }));
    fireEvent.click(button()!);
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
