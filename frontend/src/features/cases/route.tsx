import { Navigate } from 'react-router';

import { useCurrentUser } from '@/features/auth/current-user';

import { CasesPage } from './CasesPage';

/** Loaded when first opened (src/app/routes.tsx). The portal opens here, so an account that may
 * not read cases (front desk, IT, communications) is taken to its own first page instead. */
export function Component() {
  const me = useCurrentUser();
  const can = me.capabilities;
  if (can.view_cases) return <CasesPage />;
  const home = can.use_registry
    ? '/families'
    : can.manage_staff
      ? '/staff'
      : can.send_announcements
        ? '/announcements'
        : '/help';
  return <Navigate to={home} replace />;
}
