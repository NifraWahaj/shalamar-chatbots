import type { Family, FamilyNumber } from './api';

export const RELATIONS = ['Mother', 'Father', 'Guardian'] as const;
export type Relation = (typeof RELATIONS)[number];

/** "923001234567" -> "0300 1234567". */
export function fmtPhone(phone: string): string {
  return phone.startsWith('92') ? `0${phone.slice(2, 5)} ${phone.slice(5)}` : phone;
}

/** "8 mo" under two years, then "3 yr". */
export function age(months: number | null | undefined): string {
  if (months == null) return '';
  return months < 24 ? `${months} mo` : `${Math.floor(months / 12)} yr`;
}

/**
 * Where a number stands, quietly: waiting for one of its children's codes (each child has their
 * own; there is no family code). An active number has access for the whole pilot.
 */
export function accessText(n: FamilyNumber): { text: string; warn: boolean } | null {
  if (n.state !== 'awaiting_otp') return null;
  return { text: "Waiting for a child's code", warn: false };
}

export function consentText(consent: string | null): string {
  if (consent === 'agreed') return 'consent given';
  if (consent === 'declined') return 'consent declined';
  return 'consent pending';
}

/** By a number (any part of it, written either way), a child's or diabetes patient's name, or an MR number. */
export function matches(f: Family, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  // Numbers are stored as 92XXXXXXXXXX; staff type them as 03XX XXXXXXX, or give the last digits
  // (which may themselves start with 0): either reading counts.
  const digits = q.replace(/\D/g, '');
  const local = digits.replace(/^0/, '92');
  return (
    (digits !== '' && f.numbers.some((n) => n.phone.includes(digits) || n.phone.includes(local))) ||
    (f.mr ?? '').toLowerCase().includes(q) ||
    f.children.some(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.mr ?? '').toLowerCase().includes(q) ||
        c.more_mrs.some((m) => m.toLowerCase().includes(q)),
    ) ||
    f.patients.some((p) => p.name.toLowerCase().includes(q) || p.mr.toLowerCase().includes(q))
  );
}

/** The families to show: those matching the search. */
export function visibleFamilies(families: Family[], query: string): Family[] {
  return families.filter((f) => matches(f, query));
}

export const registeredOn = (f: Family) =>
  f.registered_at
    ? new Date(f.registered_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
    : '';

/**
 * What needs doing for a family, if anything: a number not active, or a child's code waiting or
 * expired. Everything else is the normal state, so the list stays quiet about it.
 */
export function needsAction(f: Family): { text: string; tone: 'warn' | 'info' } | null {
  const off = f.numbers.find((n) => n.state === 'disabled');
  if (off) return { text: off.state_text, tone: 'warn' };
  if (f.children.some((c) => c.code_state === 'expired')) return { text: 'Code expired', tone: 'warn' };
  if (f.children.some((c) => c.code_state === 'waiting')) return { text: 'Waiting for code', tone: 'info' };
  return null;
}
