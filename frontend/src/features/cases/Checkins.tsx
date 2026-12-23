import { toast } from 'sonner';

import type { Schemas } from '@/api/client';
import { Button } from '@/components/ui/button';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useCheckinNow } from './api';
import { LOOK } from './colours';

type Checkin = Schemas['Checkin'];

const STATUS: Record<Checkin['status'], string> = {
  scheduled: 'Due',
  sent: 'Sent, waiting for a reply',
  answered: 'Answered',
  staff_call: 'Phone the family',
  unanswered: 'No reply',
  cancelled: 'Cancelled',
};

/** Each time the chatbot checks back on a family: when, what they answered, and what it came to. */
export function Checkins({ checkins }: { checkins: Checkin[] }) {
  return checkins.map((k, i) => (
    <div key={i} className="mb-2 rounded-md border px-2.5 py-1.5">
      <b>{STATUS[k.status]}</b>{' '}
      <span className="text-muted-foreground text-xs">
        {when(k.status === 'scheduled' ? k.due_at : (k.answered_at ?? k.sent_at), '')}
      </span>
      {k.outcome && (
        <div
          className={cn('my-1 inline-block rounded px-2 text-xs font-semibold', LOOK[k.outcome.colour].tag)}
        >
          {k.outcome.label}
        </div>
      )}
      {k.note && <p className="text-muted-foreground text-xs">{k.note}</p>}
      {k.answers.length > 0 && (
        <ol className="mt-1 list-decimal pl-4 text-xs">
          {k.answers.map((a, j) => (
            <li key={j}>
              {a.question} <b>{a.answer}</b>
            </li>
          ))}
        </ol>
      )}
    </div>
  ));
}

/** Sends a waiting check-in early, for staff who may act on cases. */
export function CheckinNow({ caseId }: { caseId: string }) {
  const me = useCurrentUser();
  const now = useCheckinNow(caseId);
  if (!me.capabilities.act_on_cases) return null;
  return (
    <Button
      size="sm"
      variant="outline"
      title="Send the check-in now instead of waiting"
      disabled={now.isPending || now.isSuccess}
      onClick={() => now.mutate(undefined, { onError: (e) => toast.error(e.message) })}
    >
      {now.isSuccess ? 'Sending…' : 'Check in now'}
    </Button>
  );
}
