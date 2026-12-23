import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type BotPart = Schemas['BotPart'];
type Data = Record<string, unknown>;

/** Every chatbot's own parts this account may see. They change only with a release. */
export function useBotParts() {
  return useQuery({
    queryKey: ['parts'],
    queryFn: () => call(api.GET('/api/v2/parts')),
    staleTime: Infinity,
  });
}

/** The address of a chatbot's own page in the menu. */
export const partHref = (p: BotPart) => `/pages/${p.programme}/${p.id}`;

/** What a part shows: about one case (`caseId`), or a page of its own. */
export function usePartData(part: BotPart, caseId?: string) {
  const key = caseId ? ['cases', caseId, 'parts', part.id] : ['parts', part.programme, part.id];
  const qc = useQueryClient();
  const data = useQuery<Data>({
    queryKey: key,
    queryFn: () =>
      caseId
        ? call(
            api.GET('/api/v2/cases/{case_id}/parts/{part_id}', {
              params: { path: { case_id: caseId, part_id: part.id } },
            }),
          )
        : call(
            api.GET('/api/v2/programmes/{programme}/parts/{part_id}', {
              params: { path: { programme: part.programme, part_id: part.id } },
            }),
          ),
    refetchInterval: 15_000,
  });
  const act = useMutation<Data, Error, Data>({
    mutationFn: (body) =>
      caseId
        ? call(
            api.POST('/api/v2/cases/{case_id}/parts/{part_id}', {
              params: { path: { case_id: caseId, part_id: part.id } },
              body,
            }),
          )
        : call(
            api.POST('/api/v2/programmes/{programme}/parts/{part_id}', {
              params: { path: { programme: part.programme, part_id: part.id } },
              body,
            }),
          ),
    onSettled: () => qc.invalidateQueries({ queryKey: key }),
  });
  return { data, act };
}
