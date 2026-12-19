import { useCurrentUser } from '@/features/auth/current-user';
import { useSystemStatus } from '@/features/system/api';
import { pauseReason } from '@/features/system/summary';
import { when } from '@/lib/format';

import { AppLink } from './AppLink';

/** While the chatbot is paused for every family: a red strip on every staff page, so nobody waits for families who are being told it is not available. */
export function PauseBanner() {
  const me = useCurrentUser();
  const p = useSystemStatus().data?.pause.paused;
  if (!p) return null;
  return (
    <div
      role="region"
      aria-label="Chatbot paused"
      className="bg-destructive flex flex-wrap items-center justify-center gap-x-3 gap-y-1 px-5 py-2 text-center text-[13px] text-white"
    >
      <span>
        <b>The chatbot is paused for all families</b> since {when(p.at)} by {p.by}: {pauseReason(p)}. Families
        who write are told it is not available; emergencies are still answered.
      </span>
      {me.capabilities.pause_chatbot && (
        <AppLink
          href="/availability"
          className="font-semibold whitespace-nowrap underline underline-offset-2"
        >
          Chatbot availability
        </AppLink>
      )}
    </div>
  );
}
