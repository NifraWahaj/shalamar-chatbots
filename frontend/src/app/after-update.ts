const KEY = 'reloaded-for-update';

/**
 * After an update, a page opened before it asks for files the new build no longer has. Loading
 * the page again picks up the new build. Once only, within a minute, so a real fault cannot
 * reload the page over and over.
 */
export function reloadForUpdate(): boolean {
  try {
    const last = Number(sessionStorage.getItem(KEY) ?? 0);
    if (Date.now() - last < 60_000) return false;
    sessionStorage.setItem(KEY, String(Date.now()));
  } catch {
    return false;
  }
  window.location.reload();
  return true;
}

/** A page file of an earlier build that is no longer on the server. */
export function isStaleBuild(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported module/i.test(
    message,
  );
}
