import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';
import type { paths } from '@/api/schema';
import { saveFile } from '@/lib/save-file';

export type CaseSummary = Schemas['CaseSummary'];
export type MedicineView = Schemas['MedicineView'];
export type CourseIn = Schemas['CourseIn'];
export type StudyView = Schemas['StudyView'];
export type DoctorFindingsIn = Schemas['DoctorFindingsIn'];
export type SharedCase = Schemas['SharedCase'];
/** One case's page: its chatbot's own shape (src/bots/), or the shared one (src/shalamar/cases.py). */
export type CasePage =
  paths['/api/v2/cases/{case_id}']['get']['responses'][200]['content']['application/json'];

/** A case in the shared shape. */
export const isShared = (d: CasePage): d is SharedCase => 'sections' in d;
export type AssignmentView = Schemas['AssignmentView'];

export const casesKey = ['cases'] as const;
const caseKey = (id: string) => ['cases', id] as const;
export const path = (id: string) => ({ params: { path: { case_id: id } } });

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
    refetchInterval: (q) => (['complete', 'finished'].includes(q.state.data?.state ?? '') ? 15_000 : 3_000),
  });
}

/** Opening a case is access to a child's record: the server records who opened it. */
export const recordView = (id: string) => call(api.POST('/api/v2/cases/{case_id}/views', path(id)));

/** Everything a chatbot can ask and conclude; it changes only with a release. */
export function useProgrammeChart(programme: string) {
  return useQuery({
    queryKey: ['chart', programme],
    queryFn: () => call(api.GET('/api/v2/programmes/{programme}/chart', { params: { path: { programme } } })),
    staleTime: Infinity,
  });
}

/** The agreed messages staff may send a family: each programme's chatbot has its own. They change
 * only with a release. */
export function useStaffMessages(programme: string) {
  return useQuery({
    queryKey: ['staff-messages', programme],
    queryFn: () => call(api.GET('/api/v2/staff-messages', { params: { query: { programme } } })),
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

/** The family's chatbots that this account may stop, this case's own first. */
export function useFamilyChatbots(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ['cases', id, 'chatbots'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/chatbots', path(id))),
    refetchInterval: 15_000,
    enabled,
  });
}

/** Anything done to a case refreshes the list and everything about that case. */
export function useCaseMutation<A, R>(id: string, fn: (args: A) => Promise<R>) {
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

/** Sends a waiting check-in now, in its chatbot's next round. */
/** The family's opening words, the chatbot's result and the doctor's own triage, for its study. */
export function useStudy(id: string) {
  return useQuery({
    queryKey: ['cases', id, 'study'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/study', path(id))),
    refetchInterval: 15_000,
  });
}

export function useMedicine(id: string) {
  return useQuery({
    queryKey: ['cases', id, 'medicine'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/medicine', path(id))),
    refetchInterval: 15_000,
  });
}

export const useCheckinNow = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/checkin-now', path(id))));
export const useStartMedicine = (id: string) =>
  useCaseMutation(id, (course: CourseIn) =>
    call(api.POST('/api/v2/cases/{case_id}/medicine', { ...path(id), body: { course } })),
  );
export const useStopMedicine = (id: string) =>
  useCaseMutation(id, (courseId: string) =>
    call(
      api.POST('/api/v2/cases/{case_id}/medicine/{course_id}/stop', {
        params: { path: { case_id: id, course_id: courseId } },
      }),
    ),
  );
export const useSaveStudy = (id: string) =>
  useCaseMutation(id, (body: DoctorFindingsIn) =>
    call(api.POST('/api/v2/cases/{case_id}/study', { ...path(id), body })),
  );
export const useStop = (id: string) =>
  useCaseMutation(id, (every: boolean) =>
    call(api.POST('/api/v2/cases/{case_id}/stop', { ...path(id), body: { every } })),
  );
export const useSendMessage = (id: string) =>
  useCaseMutation(id, (message: string) =>
    call(api.POST('/api/v2/cases/{case_id}/messages', { ...path(id), body: { message } })),
  );
export const useWithdraw = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/withdraw', path(id))));
export const useResume = (id: string) =>
  useCaseMutation(id, (every: boolean) =>
    call(api.POST('/api/v2/cases/{case_id}/resume', { ...path(id), body: { every } })),
  );
export const useDoctorMessage = (id: string) =>
  useCaseMutation(id, (text: string) =>
    call(api.POST('/api/v2/cases/{case_id}/doctor-chat', { ...path(id), body: { text } })),
  );
export const useDoctorEnd = (id: string) =>
  useCaseMutation(id, () => call(api.DELETE('/api/v2/cases/{case_id}/doctor-chat', path(id))));
export const useTake = (id: string) =>
  useCaseMutation(id, () => call(api.POST('/api/v2/cases/{case_id}/assignment/take', path(id))));
export const useReview = (id: string) =>
  useCaseMutation(id, (note: string) =>
    call(api.POST('/api/v2/cases/{case_id}/assignment/review', { ...path(id), body: { note } })),
  );

/** One chatbot's case data, de-identified: one row per case (the server records it). */
export async function downloadStudy(programme: string): Promise<void> {
  const res = await api.GET('/api/v2/programmes/{programme}/study.csv', {
    params: { path: { programme } },
    parseAs: 'blob',
  });
  saveFile(res, 'case-data.csv');
}
