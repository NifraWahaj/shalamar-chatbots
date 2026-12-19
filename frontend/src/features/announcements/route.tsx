import { RequireCapability } from '@/features/auth/RequireAuth';

import { AnnouncementsPage } from './AnnouncementsPage';

/** Loaded when first opened (src/app/routes.tsx). */
export function Component() {
  return (
    <RequireCapability capability="send_announcements">
      <AnnouncementsPage />
    </RequireCapability>
  );
}
