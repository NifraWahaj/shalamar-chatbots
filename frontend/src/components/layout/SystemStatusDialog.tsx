import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { StatusDot } from '@/components/StatusDot';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { useCurrentUser } from '@/features/auth/current-user';
import { useDeliveryHandled, useRecheck, useSystemStatus } from '@/features/system/api';
import { DELIVERY_ROW, summarise } from '@/features/system/summary';
import { clock } from '@/lib/format';

import { AppLink } from './AppLink';

const showError = (e: Error) => toast.error(e.message);

/** Whether the chatbot is working; administrators also see each check, and where to pause it. */
export function SystemStatusDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const me = useCurrentUser();
  const status = useSystemStatus();
  const recheck = useRecheck();
  const handled = useDeliveryHandled();
  const confirm = useConfirm();

  const s = status.data && summarise(status.data);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {s && <StatusDot state={s.state} />}
            System status
          </DialogTitle>
          <DialogDescription>{s ? s.text : 'Checking…'}</DialogDescription>
        </DialogHeader>

        {s && (
          <>
            <ul className="divide-y rounded-md border">
              {s.rows.map((row) => (
                <li
                  key={row.name}
                  className="grid grid-cols-[10px_1fr] gap-x-2.5 gap-y-0.5 px-3 py-2 text-[12.5px]"
                >
                  <StatusDot state={row.state} className="mt-1" />
                  <b className="font-semibold">{row.name}</b>
                  <span className="text-muted-foreground col-start-2">
                    {row.detail}
                    {row.name === DELIVERY_ROW &&
                      row.state === 'fail' &&
                      me.capabilities.see_system_details && (
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-danger-line text-destructive ml-1 h-6 px-2 text-[11.5px]"
                          title="Mark as handled"
                          disabled={handled.isPending}
                          onClick={async () => {
                            const ok = await confirm({
                              title: 'Mark these failed messages as handled?',
                              description:
                                'Do this once the family has been phoned. It is recorded in the Audit Log.',
                              confirmLabel: 'Mark as handled',
                            });
                            if (ok) handled.mutate(undefined, { onError: showError });
                          }}
                        >
                          Mark as handled
                        </Button>
                      )}
                  </span>
                </li>
              ))}
            </ul>
            {me.capabilities.pause_chatbot && (
              <p className="border-t pt-3 text-xs">
                <AppLink
                  href="/availability"
                  className="text-primary font-semibold underline underline-offset-2 hover:no-underline"
                  onClick={() => onOpenChange(false)}
                >
                  Chatbot availability
                </AppLink>
                <span className="text-muted-foreground">
                  : pause it for every family, or turn it back on.
                </span>
              </p>
            )}
            <div className="text-muted-foreground flex items-center justify-between text-xs">
              <span>Checked {clock(status.data.checked_at)}</span>
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                disabled={recheck.isPending}
                onClick={() => recheck.mutate(undefined, { onError: showError })}
              >
                {recheck.isPending ? 'Checking…' : 'Check now'}
              </Button>
            </div>
          </>
        )}
        {status.isError && <p className="text-destructive text-sm">{status.error.message}</p>}
      </DialogContent>
    </Dialog>
  );
}
