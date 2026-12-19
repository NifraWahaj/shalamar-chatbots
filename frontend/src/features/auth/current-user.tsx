import { createContext, use } from 'react';

import type { Me } from './api';

export const CurrentUserContext = createContext<Me | null>(null);

/** The signed-in staff member, inside <RequireAuth>. */
export function useCurrentUser(): Me {
  const me = use(CurrentUserContext);
  if (!me) throw new Error('useCurrentUser is only available inside <RequireAuth>');
  return me;
}
