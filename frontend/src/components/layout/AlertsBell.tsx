import { BellIcon } from 'lucide-react';
import { useState, type ReactNode } from 'react';

import { StatusDot } from '@/components/StatusDot';
import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { useAlerts, useMarkSeen } from '@/features/alerts/api';
import { alertLink, countLabel } from '@/features/alerts/logic';
import { useAlertNotifications } from '@/features/alerts/useAlertNotifications';
import { fmtPhone } from '@/features/registry/logic';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { AppLink } from './AppLink';

const canAskForNotifications = () => 'Notification' in window && Notification.permission === 'default';

/** Alerts for staff: the count in the bar, the list, and a pop-up and sound for new ones. */
export function AlertsBell({ opensCases }: { opensCases: boolean }) {
  const alerts = useAlerts(true);
  const seen = useMarkSeen();
  const [open, setOpen] = useState(false);
  const [askNotify, setAskNotify] = useState(canAskForNotifications);
  useAlertNotifications(alerts.data?.alerts, opensCases);

  const unseen = alerts.data?.unseen ?? 0;
  const list = alerts.data?.alerts ?? [];
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="relative grid size-[38px] shrink-0 place-items-center rounded-full text-white hover:bg-white/12"
          aria-label={unseen ? `Alerts, ${unseen} unseen` : 'Alerts'}
          title="Alerts"
        >
          <BellIcon className="size-5" />
          {unseen > 0 && (
            <b className="absolute top-0.5 right-0 h-[18px] min-w-[18px] rounded-full bg-[#E53935] px-1.5 text-center text-[11px] leading-[18px] font-bold">
              {countLabel(unseen)}
            </b>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        aria-labelledby="alerts-heading"
        className="w-[400px] max-w-[calc(100vw-1rem)] p-0"
      >
        <div className="flex items-center justify-between border-b px-3 py-2.5">
          <h2 id="alerts-heading" className="font-semibold">
            Alerts
          </h2>
          <span className="flex gap-1.5">
            {askNotify && (
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                onClick={async () => {
                  await Notification.requestPermission();
                  setAskNotify(false);
                }}
              >
                Desktop alerts on
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              onClick={() => seen.mutate(undefined)}
            >
              Mark all seen
            </Button>
          </span>
        </div>
        <div className="max-h-[60vh] overflow-y-auto">
          {list.length === 0 ? (
            <p className="text-muted-foreground px-3 py-3.5 text-[13px]">No alerts.</p>
          ) : (
            <ul>
              {list.map((a) => (
                <li
                  key={a.id}
                  className={cn(
                    'grid grid-cols-[10px_1fr_auto] items-start gap-2 border-t px-3 py-2.5 first:border-t-0',
                    a.seen_at && 'opacity-55',
                  )}
                >
                  <StatusDot
                    state={a.level === 'bad' ? 'fail' : a.level === 'info' ? 'info' : 'warn'}
                    className="mt-1.5"
                  />
                  <AlertBody href={alertLink(a, opensCases)} onOpen={() => setOpen(false)}>
                    <b>{a.title}</b>
                    <span className="text-muted-foreground text-[12.5px]">{a.detail}</span>
                    {a.phone && <span className="text-[12.5px]">Number: {fmtPhone(a.phone)}</span>}
                    <small className="text-muted-foreground text-[11.5px]">
                      {when(a.at)}
                      {a.seen_at && ` · seen by ${a.seen_by}`}
                    </small>
                  </AlertBody>
                  {!a.seen_at && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-6 px-2 text-[11.5px]"
                      title="Mark seen"
                      onClick={() => seen.mutate(a.id)}
                    >
                      Seen
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

function AlertBody(props: { href: string | null; onOpen: () => void; children: ReactNode }) {
  const column = 'flex flex-col gap-px text-[13px]';
  if (!props.href) return <div className={column}>{props.children}</div>;
  return (
    <AppLink href={props.href} onClick={props.onOpen} className={cn(column, 'hover:underline')}>
      {props.children}
    </AppLink>
  );
}
