import { RequireCapability } from '@/features/auth/RequireAuth';

import { AssessPage } from './AssessPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="record_findings">
      <AssessPage />
    </RequireCapability>
  );
}
