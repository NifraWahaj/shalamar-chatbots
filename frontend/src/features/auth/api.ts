import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, ApiError, call, type Schemas } from '@/api/client';

export type Me = Schemas['Me'];
export type Capability = keyof Me['capabilities'];

export const meKey = ['auth', 'me'] as const;

/** The signed-in staff member, or null when signed out. */
async function fetchMe(): Promise<Me | null> {
  try {
    return await call(api.GET('/api/v2/auth/me'));
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export function useMe() {
  return useQuery({ queryKey: meKey, queryFn: fetchMe, staleTime: 60_000, retry: false });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas['LoginIn']) => call(api.POST('/api/v2/auth/login', { body })),
    onSuccess: (me) => qc.setQueryData(meKey, me),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => call(api.POST('/api/v2/auth/logout')),
    onSettled: () => {
      qc.clear();
      // A full load, as the other pages do: nothing of the last session stays in memory.
      window.location.assign('/login');
    },
  });
}
