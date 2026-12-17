/**
 * "Blob was updated": what a page is told when the server has another build than it has.
 *
 * A page goes on running the build it was opened with. Blob updates often, and a tab stays
 * open for days, so without a word from here a person keeps meeting what has already been
 * fixed. There are two moments to find out.
 *
 * **A socket that opens.** An update restarts the server, which closes every socket, so each
 * one that opens asks (`connectStoreToSocket`): fetch the page as it is served now and
 * compare the files it starts from with this page's own. Their names are hashes of what is
 * in them, so this is the question itself — would a reload give you anything else? The
 * commit is stamped into two of those files (an error report names it, "What's new" lists
 * it), so a release that changed only the server counts too. When the answer is yes the
 * notice says so for as long as a notice lasts, and `stale` keeps "Reload to update" in the
 * top bar until it is pressed (`features/shell/TopBar.tsx`). The page is never reloaded for
 * anybody: they may be mid-sentence, or in a call.
 *
 * **A chunk that will not load.** Every part of the client that is not on the first load —
 * above all the overlay chunk, which every dialog, menu and popover comes from
 * (`lib/overlays.ts`), and the consoles and calls beside it — is a file named for the build
 * it belongs to. A deploy that lands while a page is open replaces those files, so the old
 * page's next import of one fails, and goes on failing: the old file answers 404 however
 * often it is asked for, and an engine that caches a failed module would refuse it even if
 * it came back. A file can go missing for a smaller reason, so this asks before it names the
 * update. Either way something is said, because an overlay draws nothing and logs; a whole
 * view goes to the error boundary, which needs to know this failure from a crash
 * (`isMissingChunk`) and says it in the view's place.
 *
 * In the built app every dynamic import goes through Vite's preload helper, which, when the
 * import rejects, dispatches `vite:preloadError` on `window` with the error as its payload
 * and then rethrows that same error unless somebody prevented the default (Vite 8's helper,
 * read in the built output). This listens for that and says each thing once per page: the
 * second failure is the same news. It does not prevent the default, so the import still
 * rejects and whoever made it still hears that it failed — `lazyOverlay` draws nothing and
 * logs, as before. The dev server and vitest have no helper, so nothing is dispatched there.
 */

import { create } from 'zustand';
import { useToasts } from './toasts.ts';

export const STALE_BUILD_NOTICE = 'Blob was updated. Reload to get the new version.';
export const MISSING_CHUNK_NOTICE = 'Part of Blob didn’t load. Reload the page to try again.';

/** Whether the server is known to have another build than this page. Never goes back. */
export const useStaleBuild = create<{ stale: boolean }>(() => ({ stale: false }));

/** What every button here does. The page is served `no-cache`, so a plain reload asks for it. */
export const reload = (): void => window.location.reload();

function say(text: string): void {
  useToasts.getState().push('info', text, { label: 'Reload', run: reload });
}

/** The errors Vite's helper threw for a file that would not load. */
const missingChunks = new WeakSet<object>();

/** Whether this is the error of a file that would not load, rather than of code that ran. */
export function isMissingChunk(error: unknown): boolean {
  return typeof error === 'object' && error !== null && missingChunks.has(error);
}

const told = new Set<string>();

async function onPreloadError(event: VitePreloadErrorEvent): Promise<void> {
  if (event.payload instanceof Error) missingChunks.add(event.payload);
  // Offline, the network is the likelier story, and the same import may work once it is
  // back: no notice yet, and each is kept for a failure that means it.
  if (navigator.onLine === false) return;
  const notice = (await isOutOfDate()) ? STALE_BUILD_NOTICE : MISSING_CHUNK_NOTICE;
  if (told.has(notice)) return;
  told.add(notice);
  say(notice);
}

/** Listen for a chunk that would not load. Returns the way to stop, for the tests. */
export function installStaleBuildNotice(): () => void {
  const listen = (event: VitePreloadErrorEvent) => void onPreloadError(event);
  window.addEventListener('vite:preloadError', listen);
  return () => window.removeEventListener('vite:preloadError', listen);
}

/** The built files a page names: what it starts from, and what it has opened since. */
function builtFiles(page: Document): string[] {
  return [...page.querySelectorAll('script[src], link[href]')]
    .map((el) => el.getAttribute('src') ?? el.getAttribute('href') ?? '')
    .filter((path) => path.startsWith('/assets/'));
}

/**
 * Whether a reload would start from files this page never loaded, asking the server until it
 * once says yes. A page that names none — the dev server's, a proxy's sign-in — is no news,
 * and neither is a failure: a server still starting is asked again by the next socket.
 */
async function isOutOfDate(): Promise<boolean> {
  if (useStaleBuild.getState().stale) return true;
  try {
    const mine = builtFiles(document);
    if (mine.length === 0) return false;
    // `no-cache` asks the server whatever the browser holds, and costs a 304 when the
    // answer is the same.
    const response = await fetch('/', { cache: 'no-cache' });
    if (!response.ok) return false;
    const served = new DOMParser().parseFromString(await response.text(), 'text/html');
    if (builtFiles(served).every((file) => mine.includes(file))) return false;
  } catch {
    return false;
  }
  useStaleBuild.setState({ stale: true });
  return true;
}

/** Ask, and say so the first time the answer is yes. Every socket that opens calls this. */
export async function checkForNewBuild(): Promise<void> {
  if (useStaleBuild.getState().stale) return;
  if (await isOutOfDate()) say(STALE_BUILD_NOTICE);
}
