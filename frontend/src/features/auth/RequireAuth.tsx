import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router';

import { FullPageMessage } from '@/components/FullPageMessage';

import { useMe, type Capability } from './api';
import { CurrentUserContext, useCurrentUser } from './current-user';

/** Signed-in staff only; anyone else is sent to sign in and brought back afterwards. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <FullPageMessage title="Loading…" />;
  if (me.isError) {
    return (
      <FullPageMessage
        title="Could not reach the server"
        detail={me.error.message}
        action={{ label: 'Try again', onClick: () => void me.refetch() }}
      />
    );
  }
  if (!me.data) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <CurrentUserContext value={me.data}>{children}</CurrentUserContext>;
}

/** A page for accounts with this capability (decided by the server, /auth/me). */
export function RequireCapability({ capability, children }: { capability: Capability; children: ReactNode }) {
  const me = useCurrentUser();
  if (me.capabilities[capability]) return children;
  return (
    <FullPageMessage
      title="You do not have access to this page"
      detail={`You are signed in as ${me.name} (${me.role_titles.join(', ')}).`}
      link={{ label: 'Go to Triage Cases', href: '/admin' }}
    />
  );
}
