import { useQuery } from '@tanstack/react-query';

import { api, call, type Schemas } from '@/api/client';
import { registryKey, useRegistryMutation } from '@/features/registry/api';
import { issuedCode, type IssuedCodes } from '@/features/registry/codes';

export type Family = Schemas['Family'];
export type RegisteredChild = Schemas['RegisteredChild'];
export type CodesIssued = Schemas['CodesIssued'];

/** The family on this number, with its children. Polled, so a code a family sends shows without a reload. */
export const useFamily = (phone: string) =>
  useQuery({
    queryKey: [...registryKey, 'family', phone],
    queryFn: () => call(api.POST('/api/v2/registry/children/family', { body: { phone } })),
    refetchInterval: 10_000,
  });

/** A child's code, for the popup and the slip. */
export const childCodes = (
  title: string,
  form: { name: string; slip_line: string[] },
  out: Pick<CodesIssued, 'codes' | 'code_hours'>,
): IssuedCodes => ({
  title,
  codes: out.codes.map((c) => issuedCode(form, c, c.child, c.relation)),
  hours: out.code_hours,
  warnings: [],
});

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
