import { RequireCapability } from '@/features/auth/RequireAuth';

import { RegistryPage } from './RegistryPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="use_registry">
      <RegistryPage />
    </RequireCapability>
  );
}
