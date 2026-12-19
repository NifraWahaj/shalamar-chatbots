import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type Alert = Schemas['Alert'];

export const alertsKey = ['alerts'] as const;

/** Every eight seconds, also in a background tab, so a new alert reaches staff quickly. */
export function useAlerts(enabled: boolean) {
  return useQuery({
    queryKey: alertsKey,
    queryFn: () => call(api.GET('/api/v2/alerts')),
    enabled,
    refetchInterval: 8_000,
    refetchIntervalInBackground: true,
  });
}

/** One alert seen, or (no id) all of them. */
export function useMarkSeen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id?: number) =>
      call(api.POST('/api/v2/alerts/seen', { body: id === undefined ? {} : { id } })),
    onSettled: () => qc.invalidateQueries({ queryKey: alertsKey }),
  });
}
