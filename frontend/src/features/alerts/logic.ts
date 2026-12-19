import type { Alert } from './api';

/** Where an alert takes you: its case. */
export function alertLink(a: Pick<Alert, 'kind' | 'assessment_id'>): string {
  return a.assessment_id ? `/admin?id=${encodeURIComponent(a.assessment_id)}` : '/admin';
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
