import { RequireCapability } from '@/features/auth/RequireAuth';

import { AuditPage } from './AuditPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="read_audit">
      <AuditPage />
    </RequireCapability>
  );
}
