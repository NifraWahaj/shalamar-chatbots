import type { NavigateFunction } from 'react-router';

import { isSpaPath } from './paths';

/** Go to a page: routed within this app, or a full load for the server's own pages. */
export function openHref(href: string, navigate: NavigateFunction, options?: { replace?: boolean }): void {
  if (isSpaPath(href)) void navigate(href, options);
  else if (options?.replace) window.location.replace(href);
  else window.location.assign(href);
}
