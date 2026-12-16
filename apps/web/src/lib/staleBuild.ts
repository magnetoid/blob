/**
 * "Blob was updated": what a page is told when the server has a newer build than it has.
 *
 * A page goes on running the build it was opened with. Blob updates often, and a tab stays
 * open for days, so without a word from here a person keeps meeting what has already been
 * fixed. There are two ways to learn it.
 *
 * **Asking.** An update restarts the server, which closes every socket, so each socket that
 * opens asks (`connectStoreToSocket`): fetch the page as it is served now and compare the
 * files it starts from with this page's own. Those names are hashes of what is in them, so
 * this is the question itself — would a reload give you anything else? — where a commit
 * would have to be stamped by whoever built the image, and changes when nothing here did.
 * When the answer is yes the notice says so for as long as a notice lasts, and `stale`
 * keeps "Reload to update" in the top bar until it is pressed (`features/shell/TopBar.tsx`).
 * The page is never reloaded for anybody: they may be mid-sentence, or in a call.
 *
 * **Failing.** Every part of the client that is not on the first load — above all the
 * overlay chunk, which every dialog, menu and popover comes from (`lib/overlays.ts`), and
 * the consoles and calls beside it — is a file named for the build it belongs to. A deploy
 * that lands while a page is open replaces those files, so the old page's next import of one
 * fails, and goes on failing: the old file answers 404 however often it is asked for, and an
 * engine that caches a failed module would refuse it even if it came back. An overlay draws
 * nothing and logs, so this is said even where the notice above has come and gone; a whole
 * view goes to the error boundary, which says it in the view's place.
 *
 * In the built app every dynamic import goes through Vite's preload helper, which, when the
 * import rejects, dispatches `vite:preloadError` on `window` and then rethrows unless
 * somebody prevented the default (Vite 8's helper, read in the built output). This listens
 * for that and says it once per page: the second failure is the same news. It does not
 * prevent the default, so the import still rejects and whoever made it still hears that it
 * failed — `lazyOverlay` draws nothing and logs, as before. The dev server and vitest have
 * no helper, so nothing is dispatched there.
 */

import { create } from 'zustand';
import { useToasts } from './toasts.ts';

export const STALE_BUILD_NOTICE = 'Blob was updated. Reload to get the new version.';

/** Whether the server is known to have a newer build than this page. Never goes back. */
export const useStaleBuild = create<{ stale: boolean }>(() => ({ stale: false }));

/** What both buttons do. The page is served `no-cache`, so a plain reload asks for it. */
export const reload = (): void => window.location.reload();

function say(): void {
  useToasts.getState().push('info', STALE_BUILD_NOTICE, { label: 'Reload', run: reload });
}

let told = false;

function onPreloadError(): void {
  // Whether it was an update is worth knowing for certain, and every time: it decides what
  // the view that could not open says in its place (`components/ErrorBoundary.tsx`).
  void checkForNewBuild();
  if (told) return;
  // Offline, the network is the likelier story, and the same import may work once it is
  // back: no notice yet, and the one notice is kept for a failure that means it.
  if (navigator.onLine === false) return;
  told = true;
  say();
}

/** Listen for a chunk that would not load. Returns the way to stop, for the tests. */
export function installStaleBuildNotice(): () => void {
  window.addEventListener('vite:preloadError', onPreloadError);
  return () => window.removeEventListener('vite:preloadError', onPreloadError);
}

/** The built files a page names: what it starts from, and what it has opened since. */
function builtFiles(page: Document): string[] {
  return [...page.querySelectorAll('script[src], link[href]')]
    .map((el) => el.getAttribute('src') ?? el.getAttribute('href') ?? '')
    .filter((path) => path.startsWith('/assets/'));
}

/**
 * Ask whether a reload would start from files this page never loaded, and say so if it
 * would. A page that names none — the dev server's, a proxy's sign-in — is no news, and
 * neither is a failure: a server still starting is asked again by the next socket.
 */
export async function checkForNewBuild(): Promise<void> {
  if (useStaleBuild.getState().stale) return;
  try {
    const mine = builtFiles(document);
    if (mine.length === 0) return;
    // `no-cache` asks the server whatever the browser holds, and costs a 304 when the
    // answer is the same.
    const response = await fetch('/', { cache: 'no-cache' });
    if (!response.ok) return;
    const served = new DOMParser().parseFromString(await response.text(), 'text/html');
    if (builtFiles(served).every((file) => mine.includes(file))) return;
  } catch {
    return;
  }
  useStaleBuild.setState({ stale: true });
  say();
}
