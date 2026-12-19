import { useCallback } from 'react';

import { ApiError } from '@/api/client';
import { useConfirm } from '@/components/confirm-context';

type Duplicate = { name: string; family: string };

/**
 * A child who may already be registered (same date of birth, similar name): staff decide.
 * "Register anyway" sends the request again with confirm_duplicate (recorded in the Audit
 * Log); otherwise the page shows the family the child may already be in.
 */
export function useDuplicateCheck(showFamily: (search: string, name: string) => void) {
  const confirm = useConfirm();
  return useCallback(
    async <T>(run: (confirmDuplicate: boolean) => Promise<T>): Promise<T> => {
      try {
        return await run(false);
      } catch (e) {
        const d =
          e instanceof ApiError && e.isDuplicate
            ? (e.body.duplicate as Duplicate[] | undefined)?.[0]
            : undefined;
        if (!d) throw e;
        const anyway = await confirm({
          title: 'Possibly already registered',
          description: (e as ApiError).message,
          confirmLabel: 'Different child: register anyway',
          cancelLabel: 'Show me that family',
        });
        if (anyway) return run(true);
        showFamily(d.family.slice(-4), d.name);
        throw new ApiError(400, {
          error: `Not registered: showing the family that may already have ${d.name}.`,
        });
      }
    },
    [confirm, showFamily],
  );
}
