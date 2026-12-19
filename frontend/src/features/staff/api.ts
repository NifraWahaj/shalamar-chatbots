import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type StaffMember = Schemas['StaffMember'];
export type StaffCatalogue = Schemas['StaffCatalogue'];
export type StaffChange = Schemas['StaffChange'];

export const staffKey = ['staff'] as const;
export const optionsKey = ['staff', 'options'] as const;

export function useStaff() {
  return useQuery({ queryKey: staffKey, queryFn: () => call(api.GET('/api/v2/staff')) });
}

/** The roles and job titles: they change on Roles and permissions, which refreshes this when it saves. */
export function useStaffOptions() {
  return useQuery({
    queryKey: optionsKey,
    queryFn: () => call(api.GET('/api/v2/staff/options')),
    staleTime: Infinity,
  });
}

export function useCreateStaff() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas['StaffIn']) => call(api.POST('/api/v2/staff', { body })),
    onSettled: () => qc.invalidateQueries({ queryKey: staffKey, exact: true }),
  });
}

export function useChangeStaff() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: StaffChange & { id: string }) =>
      call(api.PATCH('/api/v2/staff/{staff_id}', { params: { path: { staff_id: id } }, body })),
    onSettled: () => qc.invalidateQueries({ queryKey: staffKey, exact: true }),
  });
}

/** Active accounts first, then deactivated; by name within each. */
export function sortStaff(staff: StaffMember[]): StaffMember[] {
  return [...staff].sort((x, y) => Number(y.active) - Number(x.active) || x.name.localeCompare(y.name));
}
