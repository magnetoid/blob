/**
 * The commit this bundle was built from, on its own.
 *
 * Apart from the rest of the build's description (`lib/buildInfo.ts`) because an error
 * report names it, and error reporting is on the first load: beside the history, it put
 * sixty commit subjects in front of every first paint for one page nobody had opened.
 */

declare const __BUILD_COMMIT_SHORT__: string;

/** A value the build stamped in, or "" where it was never substituted. */
export function constant(name: string, value: () => string): string {
  try {
    return value();
  } catch {
    // A `define` that was never substituted throws a ReferenceError on read. That is
    // the vitest and tarball case, and it is not an error worth propagating.
    void name;
    return '';
  }
}

/** The commit this bundle was built from, or "" when the build could not tell. */
export const BUILD_COMMIT_SHORT = constant('short', () => __BUILD_COMMIT_SHORT__);
