import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type CaseSummary = Schemas['CaseSummary'];
export type CaseDetail = Schemas['CaseDetail'];
export type ChatMessage = Schemas['ChatMessage'];
export type Flowchart = Schemas['Flowchart'];
export type GuidelineHelp = Schemas['GuidelineHelp'];
export type AssignmentView = Schemas['AssignmentView'];
export type MedicineView = Schemas['MedicineView'];
export type CourseIn = Schemas['CourseIn'];
export type StudyView = Schemas['StudyView'];
export type DoctorFindingsIn = Schemas['DoctorFindingsIn'];
export type DiabetesCase = Schemas['DiabetesCase'];

export const casesKey = ['cases'] as const;
const caseKey = (id: string) => ['cases', id] as const;
const path = (id: string) => ({ params: { path: { case_id: id } } });

/** Every conversation, refreshed every few seconds: families are writing as staff watch. */
export function useCases() {
  return useQuery({
    queryKey: casesKey,
    queryFn: () => call(api.GET('/api/v2/cases')),
    refetchInterval: 3_000,
  });
}

/** One case, refreshed while it is still going on. */
export function useCase(id: string | null) {
  return useQuery({
    queryKey: caseKey(id ?? ''),
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}', path(id ?? ''))),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data?.state === 'complete' ? 15_000 : 3_000),
  });
}

/** One diabetes check. Reading it is recorded by the server (the patient's full name is on it). */
export function useDiabetesCase(id: string | null) {
  return useQuery({
    queryKey: ['diabetes-cases', id ?? ''],
    queryFn: () => call(api.GET('/api/v2/diabetes/cases/{case_id}', path(id ?? ''))),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data?.state === 'complete' ? 15_000 : 3_000),
  });
}

/** Opening a case is access to a child's record: the server records who opened it. */
export const recordView = (id: string) => call(api.POST('/api/v2/cases/{case_id}/views', path(id)));

// The chart, the guideline help and the agreed messages change only with a release.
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

export function useStaffMessages() {
  return useQuery({
    queryKey: ['staff-messages'],
    queryFn: () => call(api.GET('/api/v2/staff-messages')),
    staleTime: Infinity,
  });
}

export function useAssignment(id: string) {
  return useQuery({
    queryKey: ['cases', id, 'assignment'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/assignment', path(id))),
    refetchInterval: 10_000,
  });
}

export function useMedicine(id: string) {
  return useQuery({
    queryKey: ['cases', id, 'medicine'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/medicine', path(id))),
    refetchInterval: 15_000,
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

/** Anything done to a case refreshes the list and everything about that case. */
function useCaseMutation<A, R>(id: string, fn: (args: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: casesKey, exact: true }),
        qc.invalidateQueries({ queryKey: caseKey(id) }),
      ]);
    },
  });
}

export const useStop = (id: string) =>
  useCaseMutation(id, (message: string | null) =>
    call(api.POST('/api/v2/cases/{case_id}/stop', { ...path(id), body: { message } })),
  );
export const useSendMessage = (id: string) =>
  useCaseMutation(id, (message: string) =>
    call(api.POST('/api/v2/cases/{case_id}/messages', { ...path(id), body: { message } })),
  );
export const useResume = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/resume', path(id))));
export const useDoctorMessage = (id: string) =>
  useCaseMutation(id, (text: string) =>
    call(api.POST('/api/v2/cases/{case_id}/doctor-chat', { ...path(id), body: { text } })),
  );
export const useDoctorEnd = (id: string) =>
  useCaseMutation(id, () => call(api.DELETE('/api/v2/cases/{case_id}/doctor-chat', path(id))));
export const useCheckinNow = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/checkin-now', path(id))));

/** Put a finished check on the right child, when the wrong one was picked. */
export const useMoveCase = (id: string) =>
  useCaseMutation(id, (child_id: string) =>
    call(api.POST('/api/v2/cases/{case_id}/move', { ...path(id), body: { child_id } })),
  );

export const useTake = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/assignment/take', path(id))));
export const useReview = (id: string) =>
  useCaseMutation(id, (note: string) =>
    call(api.POST('/api/v2/cases/{case_id}/assignment/review', { ...path(id), body: { note } })),
  );

export const useStartMedicine = (id: string) =>
  useCaseMutation(id, (course: CourseIn) =>
    call(api.POST('/api/v2/cases/{case_id}/medicine', { ...path(id), body: { course } })),
  );
export const useStopMedicine = (id: string) =>
  useCaseMutation(id, (courseId: string) =>
    call(api.POST('/api/v2/medicine/{course_id}/stop', { params: { path: { course_id: courseId } } })),
  );

/** The file a check downloads as: triage-<the day of the check>-<its id>.json. No name in it. */
export function fhirFileName(id: string, startedAt: string): string {
  const d = new Date(startedAt);
  const day = [d.getFullYear(), d.getMonth() + 1, d.getDate()]
    .map((n) => String(n).padStart(2, '0'))
    .join('-');
  return `triage-${day}-${id}.json`;
}

/** The check as a FHIR file, downloaded (administrators; the server records it). */
export async function downloadFhir(id: string, startedAt: string): Promise<void> {
  const bundle = await call(api.GET('/api/v2/cases/{case_id}/fhir', path(id)));
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/fhir+json' }),
  );
  const link = Object.assign(document.createElement('a'), {
    href: url,
    download: fhirFileName(id, startedAt),
  });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const useSaveStudy = (id: string) =>
  useCaseMutation(id, (body: DoctorFindingsIn) =>
    call(api.POST('/api/v2/cases/{case_id}/study', { ...path(id), body })),
  );
