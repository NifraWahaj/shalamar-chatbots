import { RequireCapability } from '@/features/auth/RequireAuth';

import { StaffPage } from './StaffPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="manage_staff">
      <StaffPage />
    </RequireCapability>
  );
}
