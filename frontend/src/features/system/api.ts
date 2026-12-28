import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type SystemStatus = Schemas['SystemStatus'];
export type Paused = NonNullable<SystemStatus['pause']['paused']>;
export type ChatbotPause = SystemStatus['pause']['chatbots'][number];
export type ChatbotState = Schemas['ChatbotState'];
export type PauseIn = Schemas['PauseIn'];

export const statusKey = ['system', 'status'] as const;

const fetchStatus = (refresh: boolean) =>
  call(api.GET('/api/v2/system/status', { params: { query: { refresh } } }));

/** Checked every minute, also in a background tab: a stopped chatbot must not go unnoticed. */
export function useSystemStatus() {
  return useQuery({
    queryKey: statusKey,
    queryFn: () => fetchStatus(false),
    refetchInterval: 60_000,
    refetchIntervalInBackground: true,
  });
}

/** Run every check again now, rather than the minute-old answer. */
export function useRecheck() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => fetchStatus(true),
    onSuccess: (status) => qc.setQueryData(statusKey, status),
  });
}

export function usePause() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PauseIn) => call(api.POST('/api/v2/system/pause', { body })),
    onSettled: () => qc.invalidateQueries({ queryKey: statusKey }),
  });
}

/** Turns every chatbot back on, or one that was paused on its own. */
export function useResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (programme: string) =>
      call(api.DELETE('/api/v2/system/pause', { params: { query: { programme } } })),
    onSettled: () => qc.invalidateQueries({ queryKey: statusKey }),
  });
}

export function useDeliveryHandled() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => call(api.POST('/api/v2/system/delivery-handled')),
    onSettled: () => qc.invalidateQueries({ queryKey: statusKey }),
  });
}
