/**
 * The one window that connects an agent of your own, from wherever it is offered: the
 * sidebar, the Agents page, Settings → My agents.
 *
 * A module of its own, fetched beside the overlay chunk (`lib/lazyModule.ts`): the sidebar
 * is on the first load and hardly ever what this is for. It is asked for on the press and
 * opened once it is here, so a press before then is answered late rather than lost, and one
 * whose module will not load says so.
 */

import { createElement, useCallback, useState, type ReactNode } from 'react';
import type { MyAgent } from '../../lib/api.ts';
import { DialogPresence } from '../../components/Dialog.tsx';
import { lazyModule } from '../../lib/lazyModule.ts';

const setup = lazyModule(() => import('./ConnectAgentDialog.tsx'), 'the agent setup');

/** Exported for tests: awaited, the module is here before the first press. */
export const loadConnectAgent = setup.load;

interface Connecting {
  /** An agent you have already, to connect again; left out, a new one. */
  agent?: MyAgent | undefined;
}

export function useConnectAgent(onClosed?: () => void): {
  /** Open it: on a new agent, or on one of yours that is not connected. */
  connect: (agent?: MyAgent) => void;
  /** Drawn by the caller, outside anything that closes when the window opens. */
  dialog: ReactNode;
} {
  const [connecting, setConnecting] = useState<Connecting | null>(null);

  const connect = useCallback((agent?: MyAgent) => {
    // A failure has been said already, once, by `loadForPerson`.
    setup.loadForPerson().then(
      () => setConnecting({ agent }),
      () => undefined,
    );
  }, []);

  const close = () => {
    setConnecting(null);
    onClosed?.();
  };

  return {
    connect,
    dialog: (
      <DialogPresence when={connecting}>
        {({ agent }) => {
          const Window = setup.current()?.ConnectAgentDialog;
          return Window ? createElement(Window, { agent, onClose: close }) : null;
        }}
      </DialogPresence>
    ),
  };
}
