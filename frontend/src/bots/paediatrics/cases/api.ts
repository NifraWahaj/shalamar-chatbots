import { useQuery } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';
import { path, useCaseMutation } from '@/features/cases/api';

export type { CaseSummary } from '@/features/cases/api';
export type CaseDetail = Schemas['CaseDetail'];
export type Flowchart = Schemas['Flowchart'];
export type StudyView = Schemas['StudyView'];
export type DoctorFindingsIn = Schemas['DoctorFindingsIn'];

// The chart and the guideline help change only with a release.
export function useFlowchart() {
  return useQuery({
    queryKey: ['flowchart'],
    queryFn: () => call(api.GET('/api/v2/flowchart')),
    staleTime: Infinity,
  });
}

export function useGuidelineHelp() {
  return useQuery({
    queryKey: ['guideline-help'],
    queryFn: () => call(api.GET('/api/v2/guideline-help')),
    staleTime: Infinity,
  });
}

/** The parent's words, the chatbot's result and the doctor's own triage, for the study. */
export function useStudy(id: string) {
  return useQuery({
    queryKey: ['cases', id, 'study'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/study', path(id))),
    refetchInterval: 15_000,
  });
}

/** Put a finished check on the right child, when the wrong one was picked. */
export const useMoveCase = (id: string) =>
  useCaseMutation(id, (child_id: string) =>
    call(api.POST('/api/v2/cases/{case_id}/move', { ...path(id), body: { child_id } })),
  );

export const useSaveStudy = (id: string) =>
  useCaseMutation(id, (body: DoctorFindingsIn) =>
    call(api.POST('/api/v2/cases/{case_id}/study', { ...path(id), body })),
  );
