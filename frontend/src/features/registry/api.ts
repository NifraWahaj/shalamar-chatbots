import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';

export type RegisterForm = Schemas['RegisterForm'];
export type RegisterField = Schemas['RegisterField'];
export type RegisteredNumber = Schemas['RegisteredNumber'];
export type NumberProgramme = Schemas['NumberProgramme'];
export type RegisteredPerson = Schemas['RegisteredPerson'];
export type FoundNumber = Schemas['FoundNumber'];

export const registryKey = ['registry'] as const;

/** What to fill in for each chatbot this staff member registers for, as each declares it. */
export const useForms = () =>
  useQuery({
    queryKey: [...registryKey, 'forms'],
    queryFn: () => call(api.GET('/api/v2/registry/programmes')),
    staleTime: 5 * 60_000,
  });

/** The numbers matching a search; with none, those that need something done and today's. Polled, so
 *  a code a family sends shows without a reload. */
export const useFind = (words: string) =>
  useQuery({
    queryKey: [...registryKey, 'find', words],
    queryFn: () => call(api.POST('/api/v2/registry/find', { body: { words } })),
    refetchInterval: 10_000,
    placeholderData: keepPreviousData,
  });

export const openNumber = (phone: string) =>
  call(api.POST('/api/v2/registry/numbers/open', { body: { phone } }));

/** One number, with its people in each of this staff member's chatbots. */
export const useNumber = (phone: string) =>
  useQuery({
    queryKey: [...registryKey, 'number', phone],
    queryFn: () => openNumber(phone),
    refetchInterval: 10_000,
  });

/** Every change refreshes what the registry shows. */
export function useRegistryMutation<A, R>(fn: (args: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSettled: () => qc.invalidateQueries({ queryKey: registryKey }) });
}

export const useRegisterPerson = () =>
  useRegistryMutation((body: Schemas['RegisterPersonIn']) =>
    call(api.POST('/api/v2/registry/people', { body })),
  );

const personPath = (id: string) => ({ params: { path: { person_id: id } } });

export const useEditPerson = () =>
  useRegistryMutation(({ id, ...body }: Schemas['PersonIn'] & { id: string }) =>
    call(api.PATCH('/api/v2/registry/people/{person_id}', { ...personPath(id), body })),
  );

export const useNewCode = () =>
  useRegistryMutation(({ id, ...body }: Schemas['PersonCodeIn'] & { id: string }) =>
    call(api.POST('/api/v2/registry/people/{person_id}/code', { ...personPath(id), body })),
  );

export const useStopProgramme = () =>
  useRegistryMutation((body: Schemas['PersonCodeIn']) =>
    call(api.POST('/api/v2/registry/numbers/stop', { body })),
  );

export const useSetAccess = () =>
  useRegistryMutation((body: Schemas['AccessIn']) =>
    call(api.POST('/api/v2/registry/numbers/access', { body })),
  );

/** Correct a wrong digit in a family's number, keeping their people and their history. */
export const useChangeNumber = () =>
  useRegistryMutation((body: Schemas['NewNumberIn']) =>
    call(api.POST('/api/v2/registry/numbers/change', { body })),
  );

/** The language the chatbot writes to this family in, for a family who cannot change it themselves. */
export const useSetLanguage = () =>
  useRegistryMutation((body: Schemas['LanguageIn']) =>
    call(api.POST('/api/v2/registry/numbers/language', { body })),
  );

export const useRemoveFamily = () =>
  useRegistryMutation((phone: string) =>
    call(api.POST('/api/v2/registry/families/remove', { body: { phone } })),
  );
