import { useEffect } from 'react';

import { pageTitle } from './format';

/** "Page · Paediatric Triage" in the browser tab while this page is open. */
export function usePageTitle(page: string): void {
  useEffect(() => {
    document.title = pageTitle(page);
  }, [page]);
}
