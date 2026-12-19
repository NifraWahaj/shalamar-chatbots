import { RequireCapability } from '@/features/auth/RequireAuth';

import { AvailabilityPage } from './AvailabilityPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="pause_chatbot">
      <AvailabilityPage />
    </RequireCapability>
  );
}
