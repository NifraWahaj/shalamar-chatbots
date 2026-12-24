import { useQuery } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type Programme = Schemas['StaffMember']['programmes'][number];
export type ProgrammeInfo = Schemas['ProgrammeInfo'];

/** The programmes on the shared number, in their order, as each chatbot describes itself
 * (src/shalamar/plug.py): the pages keep no list of their own. */
export function useProgrammes(): ProgrammeInfo[] {
  const q = useQuery({
    queryKey: ['programmes'],
    queryFn: () => call(api.GET('/api/v2/programmes')),
    staleTime: 5 * 60_000,
  });
  return q.data ?? [];
}

/** A programme's name as staff read it; its id while the list loads or for one no longer there. */
export const programmeName = (all: readonly ProgrammeInfo[], id: string) =>
  all.find((p) => p.id === id)?.name ?? id;

/** The programmes a staff member works in: those ticked for them, or every one if a role gives it. */
export const programmesOf = (
  staff: Pick<Schemas['StaffMember'], 'programmes' | 'every_programme'>,
  all: readonly ProgrammeInfo[],
) => (staff.every_programme ? [...all] : all.filter((p) => staff.programmes.includes(p.id)));

/** The programmes a staff member works in, in words. */
export const programmeNames = (all: readonly ProgrammeInfo[], v: readonly Programme[]) =>
  v.map((p) => programmeName(all, p)).join(', ') || 'None';
