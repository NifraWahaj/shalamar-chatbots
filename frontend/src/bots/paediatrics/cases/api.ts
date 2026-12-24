import { useQuery } from '@tanstack/react-query';

import { api, call } from '@/api/client';
import { path, useCaseMutation } from '@/features/cases/api';

/** Where this check was moved from, and the children of the family it could be moved to. */
export const useMoves = (id: string) =>
  useQuery({
    queryKey: ['cases', id, 'move'],
    queryFn: () => call(api.GET('/api/v2/cases/{case_id}/move', path(id))),
  });

/** Put a finished check on the right child, when the wrong one was picked. */
export const useMoveCase = (id: string) =>
  useCaseMutation(id, (child_id: string) =>
    call(api.POST('/api/v2/cases/{case_id}/move', { ...path(id), body: { child_id } })),
  );
