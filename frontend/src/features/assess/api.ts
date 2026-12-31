import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type AssessChild = Schemas['AssessChild'];
export type AssessForm = Schemas['AssessForm'];
export type DoctorFindingsIn = Schemas['DoctorFindingsIn'];

/** What the doctor chooses from, for each chatbot with a study (src/shalamar/assess.py). */
export function useForms() {
  return useQuery({ queryKey: ['assess', 'forms'], queryFn: () => call(api.GET('/api/v2/assess/forms')) });
}

/** Today's patients, or those matching a search: who they are, never the chatbot's result. */
export function usePatients(q: string) {
  return useQuery({
    queryKey: ['assess', 'patients', q],
    queryFn: () => call(api.GET('/api/v2/assess', { params: { query: { q } } })),
    refetchInterval: q ? false : 30_000,
  });
}

/** The doctor's own assessment; recorded again only by them. */
export function useRecord(caseId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: DoctorFindingsIn) =>
      call(api.POST('/api/v2/assess/{case_id}', { params: { path: { case_id: caseId } }, body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['assess', 'patients'] }),
  });
}
