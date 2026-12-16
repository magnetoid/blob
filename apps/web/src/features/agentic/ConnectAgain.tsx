/** Connect, on the answer an agent of yours could not give because it was not connected.
 *
 * Somebody finds out that an agent has gone — its laptop asleep, its command closed — by
 * asking it something, so the way back is here and not only in Settings.
 *
 * Whose agent it is is never in a run, which the whole channel sees: the person who asked
 * looks among their own, on the agent's latest run alone, so a history of failures costs
 * one request and shows one button.
 */

import type { AgentRunView } from '@blob/shared';
import { AGENT_NOT_CONNECTED } from '@blob/shared';
import { api } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';
import { useFetch } from '../../lib/useFetch.ts';
import { useRunIds } from '../../lib/useRuns.ts';
import { useConnectAgent } from './useConnectAgent.tsx';

export function ConnectAgain({ run }: { run: AgentRunView }) {
  const mayBeYours = useStore(
    (s) =>
      s.ownAgentsAllowed &&
      run.error === AGENT_NOT_CONNECTED &&
      run.initiatedByUserId === s.currentUser?.id,
  );
  const since = useRunIds(
    (other) => mayBeYours && other.pluginId === run.pluginId && other.startedAt > run.startedAt,
    () => 0,
  );
  return mayBeYours && since.length === 0 ? <IfYours pluginId={run.pluginId} /> : null;
}

function IfYours({ pluginId }: { pluginId: string }) {
  const { data: agent, reload } = useFetch(
    async () => (await api.agents.mine()).agents.find((own) => own.id === pluginId) ?? null,
    [pluginId],
  );
  const { connect, dialog } = useConnectAgent(reload);
  const away = agent?.runtime === 'socket' && agent.status === 'enabled' && !agent.online;

  return (
    <>
      {away && (
        <button
          type="button"
          className="btn btn-agent agent-run-stop"
          aria-label={`Connect ${agent.name}`}
          onClick={() => connect(agent)}
        >
          Connect
        </button>
      )}
      {dialog}
    </>
  );
}
