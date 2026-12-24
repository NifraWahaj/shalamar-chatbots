import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type AnnouncementIn = Schemas['AnnouncementIn'];
export type AudienceIn = Schemas['AudienceIn'];
export type Reach = Schemas['AnnouncementReach'];
export type Recipients = Schemas['Recipients'];
export type AnnouncementRow = Schemas['AnnouncementRow'];

const key = ['announcements'] as const;

export const useAnnouncements = () =>
  useQuery({ queryKey: key, queryFn: () => call(api.GET('/api/v2/announcements')) });

export const useRecipients = () =>
  useQuery({
    queryKey: [...key, 'recipients'],
    queryFn: () => call(api.GET('/api/v2/announcements/recipients')),
  });

export const usePreview = (body: AudienceIn | null) =>
  useQuery({
    queryKey: [...key, 'preview', body],
    queryFn: () => call(api.POST('/api/v2/announcements/preview', { body: body as AudienceIn })),
    enabled: body !== null,
  });

export function useSend() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AnnouncementIn) => call(api.POST('/api/v2/announcements', { body })),
    onSettled: () => qc.invalidateQueries({ queryKey: key }),
  });
}
