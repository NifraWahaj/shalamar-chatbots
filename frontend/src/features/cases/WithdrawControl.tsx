import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import { useWithdraw, type CaseSummary } from './api';

type Props = {
  c: CaseSummary;
  /** Asked for in the case's menu, and not yet confirmed. */
  asking: boolean;
  onAsking: (on: boolean) => void;
};

/**
 * The family asked Shalamar to stop taking part in this programme's study: staff withdraw them.
 * They get no more messages for it and are left out of its study export from then on; what they
 * said before is kept. Asked once more before it is done: it cannot be undone from here.
 */
export function WithdrawControl({ c, asking, onAsking }: Props) {
  const me = useCurrentUser();
  const withdraw = useWithdraw(c.id);

  if (c.withdrawn_at) {
    return (
      <p className="text-muted-foreground text-[13px]">Withdrawn from the study · {when(c.withdrawn_at)}</p>
    );
  }
  if (!asking || !me.capabilities.withdraw_family) return null;
  return (
    <div className="border-danger-line bg-danger-bg/50 grid gap-2 rounded-lg border p-3 text-[13px]">
      <p>
        Withdraw this family from the study? Do this only when they have asked Shalamar to stop taking part.
        They receive no further messages, check-ins or reminders from this chatbot, and are left out of the
        study export from now on. Their earlier conversations are kept.
      </p>
      <span className="flex gap-2">
        <Button
          size="sm"
          variant="destructive"
          disabled={withdraw.isPending}
          onClick={() => {
            withdraw
              .mutateAsync(undefined)
              .then(() => onAsking(false))
              .catch((e: unknown) => toast.error(`Could not withdraw: ${(e as Error).message}`));
          }}
        >
          Withdraw
        </Button>
        <Button size="sm" variant="outline" onClick={() => onAsking(false)}>
          Cancel
        </Button>
      </span>
    </div>
  );
}
