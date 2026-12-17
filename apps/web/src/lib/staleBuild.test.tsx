// @vitest-environment happy-dom
/**
 * "Blob was updated", said once.
 *
 * In the built app a dynamic import that fails is reported by Vite's preload helper — an
 * event on `window`, `vite:preloadError`, then the error rethrown unless somebody prevented
 * the default (`lib/staleBuild.ts`). Neither the dev server nor vitest has that helper, so
 * the chunk below fails the way the build makes it fail: the event, then the error. What
 * could quietly go wrong is a notice for every overlay that tries, the failure no longer
 * reaching the overlay that asked, and a deploy blamed for a dropped connection.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render } from '@testing-library/react';

const BARREL = '../components/overlays/index.ts';

/** How often the chunk was asked for, and whether anybody stopped the helper's rethrow. */
const asked = { count: 0, prevented: [] as boolean[] };

/**
 * Fresh copies of everything that keeps state between calls — the notice's "said it", the
 * toasts, the overlay loader's memo — over an overlay chunk a deploy has replaced.
 */
async function withTheChunkGone({ updated }: { updated: boolean }) {
  vi.resetModules();
  asked.count = 0;
  asked.prevented = [];
  vi.doMock(BARREL, () => {
    asked.count += 1;
    // What Vite's helper does with the rejection, in the order it does it. (vitest hands the
    // importer its own error, with this one as the cause.)
    const error = new TypeError('Failed to fetch dynamically imported module: /assets/overlays-old.js');
    const event = Object.assign(new Event('vite:preloadError', { cancelable: true }), { payload: error });
    window.dispatchEvent(event);
    asked.prevented.push(event.defaultPrevented);
    throw error;
  });
  // This page is of one build; the server has the same one, or has moved on.
  document.head.innerHTML = '<script type="module" src="/assets/index-old1.js"></script>';
  const served = `<script type="module" src="/assets/index-${updated ? 'new2' : 'old1'}.js"></script>`;
  vi.stubGlobal('fetch', () => Promise.resolve(new Response(served)));
  const { installStaleBuildNotice, MISSING_CHUNK_NOTICE, STALE_BUILD_NOTICE } = await import('./staleBuild.ts');
  const { useToasts } = await import('./toasts.ts');
  const { loadOverlays } = await import('./overlays.ts');
  const { lazyOverlay } = await import('../components/lazyOverlay.tsx');
  const stop = installStaleBuildNotice();
  stops.push(stop);
  const said = (text: string) => useToasts.getState().toasts.filter((t) => t.text === text);
  return {
    useToasts,
    loadOverlays,
    lazyOverlay,
    notices: () => said(STALE_BUILD_NOTICE),
    missing: () => said(MISSING_CHUNK_NOTICE),
  };
}

const stops: (() => void)[] = [];

afterEach(() => {
  cleanup();
  for (const stop of stops.splice(0)) stop();
  document.head.innerHTML = '';
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.doUnmock(BARREL);
});

describe('a chunk that will not load', () => {
  it('says once that Blob was updated, however many overlays then try', async () => {
    const { useToasts, lazyOverlay, notices } = await withTheChunkGone({ updated: true });
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
    const overlays = () => [1, 2, 3].map(() => lazyOverlay(() => () => null));

    // Three overlays open at once share one attempt, and the person is told.
    const [A, B, C] = overlays();
    const first = render(
      <>
        {A && <A />}
        {B && <B />}
        {C && <C />}
      </>,
    );
    await vi.waitFor(() => expect(logged).toHaveBeenCalledTimes(3));
    expect(asked.count).toBe(1);
    await vi.waitFor(() => expect(notices()).toHaveLength(1));

    // They read it and close it, and go on opening things. Every opening asks again —
    // and fails again, the old file being gone — but the news is not new.
    useToasts.getState().dismiss(notices()[0]!.id);
    first.unmount();
    const [D, E] = overlays();
    render(
      <>
        {D && <D />}
        {E && <E />}
      </>,
    );
    await vi.waitFor(() => expect(logged).toHaveBeenCalledTimes(5));
    expect(asked.count).toBe(2);
    expect(notices()).toHaveLength(0);
    expect(useToasts.getState().toasts).toHaveLength(0);

    // Nobody stopped the rethrow, so each overlay still heard its own failure: that is
    // what drew nothing and logged.
    expect(asked.prevented).toEqual([false, false]);
    expect(logged).toHaveBeenCalledWith('overlay chunk failed to load', expect.any(Error));
  });

  it('waits while the browser is offline, where the network is the likelier story', async () => {
    const { useToasts, loadOverlays, notices } = await withTheChunkGone({ updated: true });
    const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);

    await expect(loadOverlays()).rejects.toThrow();
    await new Promise((r) => setTimeout(r, 20));
    expect(useToasts.getState().toasts).toHaveLength(0);

    // Back online and still failing: now it is the build.
    online.mockReturnValue(true);
    await expect(loadOverlays()).rejects.toThrow();
    await vi.waitFor(() => expect(notices()).toHaveLength(1));
  });

  // A file can go missing with no update behind it, and an overlay that will not load draws
  // nothing at all: something has to be said, and it has to be true.
  it('does not call it an update when the server still has this build', async () => {
    const { loadOverlays, notices, missing } = await withTheChunkGone({ updated: false });

    await expect(loadOverlays()).rejects.toThrow();

    await vi.waitFor(() => expect(missing()).toHaveLength(1));
    expect(missing()[0]!.action?.label).toBe('Reload');
    expect(notices()).toHaveLength(0);
  });

  it('knows the error of a missing file from any other', async () => {
    const { loadOverlays } = await withTheChunkGone({ updated: false });
    const { isMissingChunk } = await import('./staleBuild.ts');
    const error = new TypeError('Importing a module script failed.');

    // The same words, from somewhere else: what counts is that the helper reported it.
    expect(isMissingChunk(error)).toBe(false);
    window.dispatchEvent(Object.assign(new Event('vite:preloadError'), { payload: error }));
    expect(isMissingChunk(error)).toBe(true);
    expect(isMissingChunk('a string somebody threw')).toBe(false);
    await expect(loadOverlays()).rejects.toThrow();
  });
});

/**
 * The other way to learn it: ask. A page nobody reloads opens nothing new either, so no
 * chunk ever fails and the notice above never comes: a tab went on drawing a window that
 * had been fixed, and its owner reported the bug again. Every socket that opens is a moment to ask, because an
 * update closes all of them (`lib/store.ts`, `connectStoreToSocket`).
 */
describe('asking whether the server has a newer build', () => {
  const HTML = (js: string, css = 'index-aaaa.css') =>
    `<!doctype html><html><head><script src="/theme-boot.js"></script>
     <script type="module" crossorigin src="/assets/${js}"></script>
     <link rel="modulepreload" crossorigin href="/assets/react-same.js">
     <link rel="stylesheet" crossorigin href="/assets/${css}"></head><body><div id="root"></div></body></html>`;

  /** This page, as the build with `js` started it. */
  function started(js: string) {
    document.head.innerHTML = new DOMParser().parseFromString(HTML(js), 'text/html').head.innerHTML;
  }

  function serving(answer: () => Promise<Response>) {
    const asked = vi.fn<typeof fetch>(() => answer());
    vi.stubGlobal('fetch', asked);
    return asked;
  }

  const page = (html: string, status = 200) => () => Promise.resolve(new Response(html, { status }));

  async function fresh() {
    vi.resetModules();
    const { checkForNewBuild, installStaleBuildNotice, useStaleBuild, STALE_BUILD_NOTICE } =
      await import('./staleBuild.ts');
    const { useToasts } = await import('./toasts.ts');
    return {
      checkForNewBuild,
      installStaleBuildNotice,
      stale: () => useStaleBuild.getState().stale,
      notices: () => useToasts.getState().toasts.filter((t) => t.text === STALE_BUILD_NOTICE),
      dismiss: () => useToasts.setState({ toasts: [] }),
    };
  }

  afterEach(() => {
    document.head.innerHTML = '';
    vi.unstubAllGlobals();
  });

  it('says so when the page it serves starts from other files', async () => {
    started('index-old1.js');
    const asked = serving(page(HTML('index-new2.js')));
    const { checkForNewBuild, stale, notices } = await fresh();

    await checkForNewBuild();

    expect(asked).toHaveBeenCalledTimes(1);
    expect(asked.mock.calls[0]![0]).toBe('/');
    // Never the browser's own copy of the page: that is the one that may be old.
    expect(asked.mock.calls[0]![1]?.cache).toBe('no-cache');
    expect(stale()).toBe(true);
    expect(notices()).toHaveLength(1);
    expect(notices()[0]!.action?.label).toBe('Reload');
  });

  it('notices an update that only changed the stylesheet', async () => {
    started('index-old1.js');
    serving(page(HTML('index-old1.js', 'index-bbbb.css')));
    const { checkForNewBuild, stale } = await fresh();
    await checkForNewBuild();
    expect(stale()).toBe(true);
  });

  it('says nothing about the same build, whatever the page has loaded since', async () => {
    started('index-old1.js');
    // What Vite's helper adds to the head as chunks are opened.
    document.head.insertAdjacentHTML('beforeend', '<link rel="modulepreload" href="/assets/overlays-x.js">');
    serving(page(HTML('index-old1.js')));
    const { checkForNewBuild, stale, notices } = await fresh();
    await checkForNewBuild();
    expect(stale()).toBe(false);
    expect(notices()).toHaveLength(0);
  });

  it('says it once, and stops asking', async () => {
    started('index-old1.js');
    const asked = serving(page(HTML('index-new2.js')));
    const { checkForNewBuild, stale, notices, dismiss } = await fresh();
    await checkForNewBuild();
    dismiss();
    await checkForNewBuild();
    expect(asked).toHaveBeenCalledTimes(1);
    expect(notices()).toHaveLength(0);
    // The button in the bar is what stays.
    expect(stale()).toBe(true);
  });

  it.each([
    ['an error from a server still starting', page('no available server', 503)],
    ['a page that is not Blob — a proxy asking for a sign-in', page('<html><body>Sign in</body></html>')],
    ['no answer at all', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('takes %s for no news, and asks again next time', async (_name, answer) => {
    started('index-old1.js');
    const asked = serving(answer);
    const { checkForNewBuild, stale } = await fresh();
    await checkForNewBuild();
    expect(stale()).toBe(false);
    await checkForNewBuild();
    expect(asked).toHaveBeenCalledTimes(2);
  });

  // What the notice may claim turns on the answer, and so does what stands where the view
  // would have been (`components/ErrorBoundary.tsx`). Asked every time, where each notice is
  // said once: the first failure may have been the network's.
  it('asks as well when a chunk will not load', async () => {
    started('index-old1.js');
    const asked = serving(page('no available server', 503));
    const { stale, installStaleBuildNotice } = await fresh();
    stops.push(installStaleBuildNotice());

    window.dispatchEvent(new Event('vite:preloadError'));
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    expect(stale()).toBe(false);

    serving(page(HTML('index-new2.js')));
    window.dispatchEvent(new Event('vite:preloadError'));
    await vi.waitFor(() => expect(stale()).toBe(true));
  });

  it('asks nothing in the dev server, whose page names no built file', async () => {
    document.head.innerHTML = '<script type="module" src="/src/main.tsx"></script>';
    const asked = serving(page(HTML('index-new2.js')));
    const { checkForNewBuild, stale } = await fresh();
    await checkForNewBuild();
    expect(asked).not.toHaveBeenCalled();
    expect(stale()).toBe(false);
  });
});
