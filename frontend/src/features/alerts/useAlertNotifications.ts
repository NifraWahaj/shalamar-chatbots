import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';

import { openHref } from '@/app/navigation';
import { beep, type AlertSound } from '@/lib/beep';

import type { Alert } from './api';
import { alertLink, freshAlerts } from './logic';

// The newest alert this browser has shown, kept across pages and reloads so an alert pops
// up once, not on every page a staff member opens.
const NEWEST_KEY = 'alertNewest';

function readNewest(): number | null {
  try {
    return Number(localStorage.getItem(NEWEST_KEY)) || null;
  } catch {
    return null;
  }
}

function writeNewest(id: number): void {
  try {
    localStorage.setItem(NEWEST_KEY, String(id));
  } catch {
    /* private window: alerts may pop up again on the next page, nothing worse */
  }
}

/** For each new alert: a sound, a pop-up for the latest three, and a desktop notification if allowed. */
export function useAlertNotifications(alerts: Alert[] | undefined, opensCases: boolean): void {
  const newest = useRef<number | null>(readNewest());
  const navigate = useNavigate();

  useEffect(() => {
    if (!alerts) return;
    const { fresh, newest: top } = freshAlerts(alerts, newest.current);
    newest.current = top;
    writeNewest(top);
    if (!fresh.length) return;
    // One sound for the batch, and it is the most serious one in it: three alerts arriving
    // together should not sound like three ordinary ones if one of them is an emergency.
    const worst: AlertSound = fresh.some((a) => a.level === 'bad')
      ? 'bad'
      : fresh.every((a) => a.level === 'info')
        ? 'info'
        : 'warning';
    beep(worst);
    for (const a of fresh.slice(-3)) {
      const href = alertLink(a, opensCases);
      const open = () => href && openHref(href, navigate);
      const show = a.level === 'bad' ? toast.error : a.level === 'info' ? toast.info : toast.warning;
      show(a.title, {
        description: a.detail,
        duration: 12_000,
        ...(href && { action: { label: 'Open', onClick: open } }),
      });
      if ('Notification' in window && Notification.permission === 'granted') {
        // The computer's own notification shows on the screen even when the portal is locked or
        // behind other windows, so it names no family or child: what happened and to whom is
        // shown inside the portal (the toast above) once it is opened.
        const n = new Notification(`Shalamar Triage: ${a.level === 'bad' ? 'urgent alert' : 'new alert'}`, {
          tag: `alert-${a.id}`,
        });
        n.onclick = () => {
          window.focus();
          open();
        };
      }
    }
  }, [alerts, navigate, opensCases]);
}
