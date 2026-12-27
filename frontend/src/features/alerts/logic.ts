import type { Alert } from './api';

/** Where an alert takes you: its case, as its chatbot names it. Nowhere for someone who can't open cases,
 * or for a number no chatbot is known for: it is on no case. */
export function alertLink(a: Pick<Alert, 'case' | 'phone'>, opensCases: boolean): string | null {
  if (!opensCases || a.phone) return null;
  return a.case ? `/admin?id=${encodeURIComponent(a.case)}` : '/admin';
}

/**
 * Alerts that arrived since the newest one this browser has already seen, oldest first,
 * and the new newest. On the very first look (`newest` null) nothing counts as new, so
 * opening a page does not replay the past.
 */
export function freshAlerts(alerts: Alert[], newest: number | null): { fresh: Alert[]; newest: number } {
  const top = alerts[0]?.id ?? 0;
  if (newest === null) return { fresh: [], newest: top };
  const fresh = alerts.filter((a) => a.id > newest && !a.seen_at).reverse();
  return { fresh, newest: Math.max(newest, top) };
}

export const countLabel = (unseen: number) => (unseen > 99 ? '99+' : String(unseen));
