import { useCurrentUser } from '@/features/auth/current-user';
import { useSystemStatus } from '@/features/system/api';
import { pausedAlone, pauseReason } from '@/features/system/summary';
import { when } from '@/lib/format';

import { AppLink } from './AppLink';

/** While a chatbot is paused for every family: a red strip on every staff page, so nobody waits for families who are being told it is not available. */
export function PauseBanner() {
  const me = useCurrentUser();
  const pause = useSystemStatus().data?.pause;
  if (!pause) return null;
  const all = pause.paused;
  const lines = all
    ? [{ what: 'The chatbot is paused for all families', paused: all }]
    : pausedAlone(pause).map((one) => ({
        what: `The ${one.name} chatbot is paused for all families`,
        paused: one.paused,
      }));
  if (!lines.length) return null;
  return (
    <div
      role="region"
      aria-label="Chatbot paused"
      className="bg-destructive flex flex-wrap items-center justify-center gap-x-3 gap-y-1 px-5 py-2 text-center text-[13px] text-white"
    >
      {lines.map(({ what, paused: p }) => (
        <span key={what}>
          <b>{what}</b> since {when(p.at)} by {p.by}: {pauseReason(p)}.{' '}
          {p.finishing
            ? 'Families in the middle of a check can finish it. Others who write'
            : 'Families who write'}{' '}
          are told it is not available, with Shalamar&apos;s number and what to do in an emergency.
        </span>
      ))}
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
