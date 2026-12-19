import { RequireCapability } from '@/features/auth/RequireAuth';

import { AccessPage } from './AccessPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="manage_access">
      <AccessPage />
    </RequireCapability>
  );
}
