/** How to connect the agent a token was just made for: one line to paste.
 *
 * It used to be a download and seven lines, and each of them was a place to stop — a
 * Python too old, a package not installed, an address to change. The line fetches a script
 * from this Blob that does all of that (`tools/connect_script.py`), so the card is the
 * line, and then whether it worked.
 *
 * The token is written into the line verbatim. This is the moment it is meant to be
 * copied, it is never shown again, and a placeholder that has to be substituted by hand is
 * the step people get wrong. It goes to `sh` in its environment rather than as an argument,
 * which anybody else on that machine could list.
 *
 * What fewer people need is behind two disclosures: an agent that listens somewhere else,
 * and a machine with no `sh`. The bridge itself is a link there and not a `curl`, because
 * its route wants the session cookie, which the browser has and a terminal does not.
 */

import { useState } from 'react';

interface Props {
  agentName: string;
  botToken: string;
  /** The secret the bridge signs runs with, and the agent verifies them against. */
  signingSecret: string | null;
  /** Where to fetch the bridge from. The admin route by default; a member has their own. */
  bridgeHref?: string;
  /** Whether it is connected now, where the page can tell. Left out, nothing is said. */
  online?: boolean;
  /** Opens the conversation with it, once it is connected. */
  onMessage?: () => void;
}

/** Where Janus serves AG-UI when it runs locally, and what the bridge assumes when it is
 * told nothing (`DEFAULT_AGUI_URL` in `agent_bridge.py`). */
const DEFAULT_AGENT_URL = 'http://127.0.0.1:8642/v1/agui';

/** `value` as one word of a shell command, quoted only when it has to be. */
function shellWord(value: string): string {
  return /^[\w@%+=:,./-]+$/.test(value) ? value : `'${value.replaceAll("'", `'\\''`)}'`;
}

/** `value` as one string in PowerShell, where nothing inside single quotes means anything
 * but a quote, which is doubled. */
function powerShellString(value: string): string {
  return `'${value.replaceAll("'", "''")}'`;
}

export function DesktopAgentSetup({
  agentName,
  botToken,
  signingSecret,
  bridgeHref = '/api/admin/plugins/bridge',
  online,
  onMessage,
}: Props) {
  const [agentUrl, setAgentUrl] = useState(DEFAULT_AGENT_URL);
  const [copied, setCopied] = useState(false);

  const origin = window.location.origin;
  const address = agentUrl.trim() || DEFAULT_AGENT_URL;
  const settings: [name: string, value: string][] = [
    ['BLOB_BOT_TOKEN', botToken],
    ...(signingSecret ? [['BLOB_SIGNING_SECRET', signingSecret] as [string, string]] : []),
    ...(address === DEFAULT_AGENT_URL ? [] : [['AGENT_AGUI_URL', address] as [string, string]]),
  ];
  const given = settings.map(([name, value]) => `${name}=${shellWord(value)}`).join(' ');
  const command = `curl -fsSL ${origin}/api/agents/connect | ${given} sh`;

  const byHand: [name: string, value: string][] = [['BLOB_URL', origin], ...settings];
  // Exported, or Python is never told them. An environment of its own, because the Python on
  // many machines will not have packages installed into it.
  const onUnix = [
    ...byHand.map(([name, value]) => `export ${name}=${shellWord(value)}`),
    'python3 -m venv blob-bridge',
    "blob-bridge/bin/pip install httpx 'websockets>=14'",
    'blob-bridge/bin/python agent_bridge.py',
  ].join('\n');
  const onWindows = [
    ...byHand.map(([name, value]) => `$env:${name} = ${powerShellString(value)}`),
    'py -m venv blob-bridge',
    "blob-bridge\\Scripts\\python -m pip install httpx 'websockets>=14'",
    'blob-bridge\\Scripts\\python agent_bridge.py',
  ].join('\n');

  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // A clipboard the browser will not give us is not worth an error message: the
      // command is on screen, and one click on it selects the whole of it.
    }
  }

  return (
    <div className="admin-secret-card block">
      <div className="admin-row-title">Connect {agentName}</div>
      <div className="admin-row-meta" style={{ marginBottom: 12 }}>
        Paste this into a terminal on the Mac or Linux computer {agentName} runs on.
      </div>

      <pre className="admin-command-block is-one-line">
        <code>{command}</code>
      </pre>

      <button type="button" className="btn btn-primary" onClick={() => void copy()}>
        {copied ? 'Copied' : 'Copy command'}
      </button>

      {online !== undefined && (
        // Always in the page, so that the change is announced when it comes.
        <p className="agent-connect-status" role="status">
          <span className="agent-connect-dot" data-online={online} aria-hidden="true" />
          {online ? `${agentName} is connected.` : `Waiting for ${agentName} to connect…`}
          {online && onMessage && (
            <button type="button" className="btn btn-ghost" onClick={onMessage}>
              Message {agentName}
            </button>
          )}
        </p>
      )}

      <p className="pref-hint" style={{ margin: '10px 0 0' }}>
        Leave that terminal open: {agentName} is online while the command runs. The command
        holds {agentName}&rsquo;s password and is shown only now, so do not share it.
      </p>
      <p className="pref-hint" style={{ margin: '10px 0 0' }}>
        To use {agentName} in a channel, add it there first. It never sees a mention in a
        channel it is not in.
      </p>

      <details className="agent-connect-more">
        <summary>It listens on another address</summary>
        <label className="pref-label" htmlFor="agent-agui-url">
          Where the agent serves AG-UI
        </label>
        <input
          id="agent-agui-url"
          className="input"
          value={agentUrl}
          onChange={(event) => setAgentUrl(event.target.value)}
          spellCheck={false}
        />
        <p className="pref-hint" style={{ margin: '6px 0 0' }}>
          The command above changes with it. For Janus, leave it as it was.
        </p>
      </details>

      <details className="agent-connect-more">
        <summary>Set it up by hand, or on Windows</summary>
        <p className="pref-hint" style={{ margin: '0 0 8px' }}>
          <a className="btn btn-ghost" href={bridgeHref} download="agent_bridge.py">
            Download agent_bridge.py
          </a>{' '}
          It needs Python 3.9 or newer. In a terminal, go to the folder it is in, then paste
          the lines for your computer.
        </p>
        <div className="pref-label">Mac or Linux</div>
        <pre className="admin-command-block">
          <code>{onUnix}</code>
        </pre>
        <div className="pref-label">Windows, in PowerShell</div>
        <pre className="admin-command-block">
          <code>{onWindows}</code>
        </pre>
      </details>
    </div>
  );
}
