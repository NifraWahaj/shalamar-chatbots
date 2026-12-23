import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import { useWithdraw, type CaseSummary } from './api';

/**
 * The family asked Shalamar to stop taking part in this programme's study: staff withdraw them.
 * They get no more messages for it and are left out of its study export from then on; what they
 * said before is kept. Asked once more before it is done: it cannot be undone from here.
 */
export function WithdrawControl({ c }: { c: CaseSummary }) {
  const me = useCurrentUser();
  const withdraw = useWithdraw(c.id);
  const [asking, setAsking] = useState(false);

  if (c.withdrawn_at) {
    return (
      <p className="text-muted-foreground text-[13px]">Withdrawn from the study · {when(c.withdrawn_at)}</p>
    );
  }
  if (!me.capabilities.act_on_cases) return null;
  if (!asking) {
    return (
      <Button size="sm" variant="outline" onClick={() => setAsking(true)}>
        Withdraw from study
      </Button>
    );
  }
  return (
    <div className="border-danger-line bg-danger-bg/50 grid gap-2 rounded-lg border p-3 text-[13px]">
      <p>
        Withdraw this family from the study? Do this only when they have asked Shalamar to stop taking part.
        They get no more messages, check-ins or reminders from this chatbot, and are left out of the study
        export from now on. What they said before is kept.
      </p>
      <span className="flex gap-2">
        <Button
          size="sm"
          variant="destructive"
          disabled={withdraw.isPending}
          onClick={() => {
            withdraw
              .mutateAsync(undefined)
              .then(() => setAsking(false))
              .catch((e: unknown) => toast.error(`Could not withdraw: ${(e as Error).message}`));
          }}
        >
          Withdraw
        </Button>
        <Button size="sm" variant="outline" onClick={() => setAsking(false)}>
          Cancel
        </Button>
      </span>
    </div>
  );
}
