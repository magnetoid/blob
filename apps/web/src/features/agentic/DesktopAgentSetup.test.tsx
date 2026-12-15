// @vitest-environment happy-dom
/** The one command a new agent is handed, and what it says when the agent is somewhere
 * other than where the command looks first. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DesktopAgentSetup } from './DesktopAgentSetup.tsx';

afterEach(cleanup);
vi.stubGlobal('location', { origin: 'https://chat.example.com' });

function command() {
  return screen.getByText(/^curl /).textContent ?? '';
}

describe('DesktopAgentSetup', () => {
  it('is one line, whole, with the token handed to sh in its environment', () => {
    render(<DesktopAgentSetup agentName="Rex" botToken="blob-bot-abc" signingSecret="s3-_x" />);
    expect(command()).toBe(
      'curl -fsSL https://chat.example.com/api/agents/connect | ' +
        'BLOB_BOT_TOKEN=blob-bot-abc BLOB_SIGNING_SECRET=s3-_x sh',
    );
  });

  it('copies exactly that line', async () => {
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    render(<DesktopAgentSetup agentName="Rex" botToken="t" signingSecret={null} />);
    fireEvent.click(screen.getByRole('button', { name: 'Copy command' }));
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(command());
    expect(command()).not.toContain('BLOB_SIGNING_SECRET');
  });

  it('carries another address only when there is one, quoted for the shell', () => {
    render(<DesktopAgentSetup agentName="Rex" botToken="t" signingSecret={null} />);
    const address = screen.getByLabelText('Where the agent serves AG-UI');

    fireEvent.change(address, { target: { value: 'http://localhost:9000/agent' } });
    expect(command()).toContain(' AGENT_AGUI_URL=http://localhost:9000/agent sh');

    fireEvent.change(address, { target: { value: "http://localhost:9000/a?b=1&c='x'" } });
    expect(command()).toContain(
      String.raw` AGENT_AGUI_URL='http://localhost:9000/a?b=1&c='\''x'\''' sh`,
    );

    fireEvent.change(address, { target: { value: ' ' } });
    expect(command()).not.toContain('AGENT_AGUI_URL');
  });

  it('sets every value by hand so that Python is told it, on each kind of computer', () => {
    render(<DesktopAgentSetup agentName="Rex" botToken="t" signingSecret="s3" />);
    fireEvent.change(screen.getByLabelText('Where the agent serves AG-UI'), {
      target: { value: "http://localhost:9000/it's" },
    });

    // Without `export` they are the shell's own, and the bridge says BLOB_URL is not set.
    expect(screen.getByText(/^export /).textContent?.split('\n').slice(0, 4)).toEqual([
      'export BLOB_URL=https://chat.example.com',
      'export BLOB_BOT_TOKEN=t',
      'export BLOB_SIGNING_SECRET=s3',
      String.raw`export AGENT_AGUI_URL='http://localhost:9000/it'\''s'`,
    ]);
    expect(screen.getByText(/^\$env:/).textContent?.split('\n').slice(0, 4)).toEqual([
      "$env:BLOB_URL = 'https://chat.example.com'",
      "$env:BLOB_BOT_TOKEN = 't'",
      "$env:BLOB_SIGNING_SECRET = 's3'",
      "$env:AGENT_AGUI_URL = 'http://localhost:9000/it''s'",
    ]);
  });

  it('says nothing about being connected where the page cannot tell', () => {
    render(<DesktopAgentSetup agentName="Rex" botToken="t" signingSecret={null} />);
    expect(screen.queryByRole('status')).toBeNull();
  });
});
