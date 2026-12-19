import { RequireCapability } from '@/features/auth/RequireAuth';

import { HelpPage } from './HelpPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="view_training">
      <HelpPage />
    </RequireCapability>
  );
}
