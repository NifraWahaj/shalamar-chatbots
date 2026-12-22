import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type Family = Schemas['Family'];
export type FamilyNumber = Schemas['FamilyNumber'];
export type RegisteredChild = Schemas['RegisteredChild'];
export type CodesIssued = Schemas['CodesIssued'];
export type ChildIn = Schemas['ChildIn'];

const registryKey = ['registry'] as const;
export const familiesKey = [...registryKey, 'families'] as const;

export function useFamilies() {
  // Polled, so a code a family sends shows as Active without a reload.
  return useQuery({
    queryKey: familiesKey,
    queryFn: () => call(api.GET('/api/v2/registry/families')),
    refetchInterval: 10_000,
  });
}

/** Every registry change refreshes the families. */
function useRegistryMutation<A, R>(fn: (args: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSettled: () => qc.invalidateQueries({ queryKey: registryKey }) });
}

export const useRegister = () =>
  useRegistryMutation((body: Schemas['RegisterIn']) => call(api.POST('/api/v2/registry/families', { body })));

export const useSetAccess = () =>
  useRegistryMutation((body: Schemas['AccessIn']) =>
    call(api.POST('/api/v2/registry/numbers/access', { body })),
  );

/** Correct a wrong digit in a family's number, keeping their children and their history. */
export const useChangeNumber = () =>
  useRegistryMutation((body: Schemas['NewNumberIn']) =>
    call(api.POST('/api/v2/registry/numbers/change', { body })),
  );

/** The language the chatbot writes to this family in, for a family who cannot change it themselves. */
export const useSetLanguage = () =>
  useRegistryMutation((body: Schemas['LanguageIn']) =>
    call(api.POST('/api/v2/registry/numbers/language', { body })),
  );

export const useAddChild = () =>
  useRegistryMutation((body: Schemas['AddChildIn']) => call(api.POST('/api/v2/registry/children', { body })));

export const useEditChild = () =>
  useRegistryMutation(({ id, ...body }: Schemas['EditChildIn'] & { id: string }) =>
    call(api.PATCH('/api/v2/registry/children/{child_id}', { params: { path: { child_id: id } }, body })),
  );

// One child: their own sign-in code, further MR numbers, the same child as another record.
const childPath = (id: string) => ({ params: { path: { child_id: id } } });

export const useNewChildCode = () =>
  useRegistryMutation(({ id, family }: { id: string; family: string }) =>
    call(api.POST('/api/v2/registry/children/{child_id}/code', { ...childPath(id), body: { family } })),
  );

export const useAddChildMr = () =>
  useRegistryMutation(({ id, family, mr }: { id: string; family: string; mr: string }) =>
    call(api.POST('/api/v2/registry/children/{child_id}/mrs', { ...childPath(id), body: { family, mr } })),
  );

export const useRemoveChildMr = () =>
  useRegistryMutation(({ id, family, mr }: { id: string; family: string; mr: string }) =>
    call(
      api.POST('/api/v2/registry/children/{child_id}/mrs/remove', { ...childPath(id), body: { family, mr } }),
    ),
  );

export const useLinkChild = () =>
  useRegistryMutation(({ id, family, same_as }: { id: string; family: string; same_as: string }) =>
    call(
      api.POST('/api/v2/registry/children/{child_id}/link', { ...childPath(id), body: { family, same_as } }),
    ),
  );

export const useUnlinkChild = () =>
  useRegistryMutation(({ id, family }: { id: string; family: string }) =>
    call(api.POST('/api/v2/registry/children/{child_id}/unlink', { ...childPath(id), body: { family } })),
  );

export const useRemoveFamily = () =>
  useRegistryMutation((phone: string) =>
    call(api.POST('/api/v2/registry/families/remove', { body: { phone } })),
  );

// Programmes (src/shalamar/programmes.py): diabetes patients registered at the desk, and which
// chatbots a number may pick from the shared menu.
export type RegisteredPatient = Schemas['RegisteredPatient'];

export const useRegisterPatient = () =>
  useRegistryMutation((body: Schemas['PatientIn']) => call(api.POST('/api/v2/registry/patients', { body })));

export const useNewPatientCode = () =>
  useRegistryMutation((body: Schemas['PhoneIn']) =>
    call(api.POST('/api/v2/registry/patients/code', { body })),
  );

export const useSetProgrammes = () =>
  useRegistryMutation((body: Schemas['ProgrammesIn']) =>
    call(api.POST('/api/v2/registry/numbers/programmes', { body })),
  );
