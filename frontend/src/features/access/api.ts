import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';
import { meKey } from '@/features/auth/api';
import { optionsKey } from '@/features/staff/api';

export type AccessView = Schemas['AccessView'];
export type AccessPolicy = Schemas['AccessPolicy'];
export type AccessPreview = Schemas['AccessPreview'];

export const accessKey = ['access'] as const;

export function useAccess() {
  return useQuery({ queryKey: accessKey, queryFn: () => call(api.GET('/api/v2/access')) });
}

/** What saving this draft would change, and what stops it: asked again as the draft changes. */
export function usePreview(draft: AccessPolicy | null) {
  return useQuery({
    queryKey: [...accessKey, 'preview', draft],
    queryFn: () => {
      // Only runs with a draft (enabled below).
      if (!draft) throw new Error('Nothing to preview.');
      return call(api.POST('/api/v2/access/preview', { body: { policy: draft } }));
    },
    enabled: draft !== null,
    placeholderData: (previous) => previous,
  });
}

export function useAccessHistory(open: boolean) {
  return useQuery({
    queryKey: [...accessKey, 'history'],
    queryFn: () => call(api.GET('/api/v2/access/history')),
    enabled: open,
  });
}

function useAfterChange() {
  const qc = useQueryClient();
  // What anyone may do may have changed: this page, Staff Accounts' options, and your own account.
  return () => {
    void qc.invalidateQueries({ queryKey: accessKey });
    void qc.invalidateQueries({ queryKey: optionsKey });
    void qc.invalidateQueries({ queryKey: meKey });
  };
}

export function useSaveAccess() {
  const done = useAfterChange();
  return useMutation({
    mutationFn: (body: Schemas['AccessPolicyIn']) => call(api.PUT('/api/v2/access', { body })),
    onSuccess: done,
  });
}

export function useResetAccess() {
  const done = useAfterChange();
  return useMutation({
    mutationFn: (note: string) => call(api.POST('/api/v2/access/reset', { body: { note } })),
    onSuccess: done,
  });
}
