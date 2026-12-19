import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query';

import { ApiError } from '@/api/client';
import { meKey } from '@/features/auth/api';

/**
 * Server data for every page. A 401 from any request means the session ended (idle for
 * eight hours, or signed out elsewhere): forgetting who is signed in sends the page to the
 * sign-in screen, which brings them back here afterwards.
 */
export function makeQueryClient(): QueryClient {
  const signedOut = (error: unknown) => {
    if (error instanceof ApiError && error.status === 401) qc.setQueryData(meKey, null);
  };
  const qc: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: signedOut }),
    mutationCache: new MutationCache({ onError: signedOut }),
    defaultOptions: {
      queries: {
        // A refusal will not change by asking again; the server restarting might.
        retry: (count, error) =>
          !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
        staleTime: 5_000,
      },
      mutations: { retry: false },
    },
  });
  return qc;
}
