import type { RegisterField } from './api';

export const RELATIONS = ['Mother', 'Father', 'Guardian'] as const;
export type Relation = (typeof RELATIONS)[number];

/** "923001234567" -> "0300 1234567". */
export function fmtPhone(phone: string): string {
  return phone.startsWith('92') ? `0${phone.slice(2, 5)} ${phone.slice(5)}` : phone;
}

/** Whether what is typed is long enough to be a whole mobile number. */
export const wholeNumber = (typed: string) => typed.replace(/\D/g, '').length >= 10;

export const registeredOn = (at: string | null) =>
  at ? new Date(at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '';

export function consentText(consent: string | null): string {
  if (consent === 'agreed') return 'Consent given';
  if (consent === 'declined') return 'Consent declined';
  if (consent === 'withdrawn') return 'Consent withdrawn';
  return 'Consent pending';
}

/** What needs doing for a number in the list, if anything. */
export const NEEDS = {
  off: { text: 'Switched off', tone: 'warn' },
  expired: { text: 'Code expired', tone: 'warn' },
  waiting: { text: 'Waiting for code', tone: 'info' },
} as const;

export const capital = (words: string) => words.replace(/^./, (c) => c.toUpperCase());

/** A field's label inside a sentence: "date of birth", but "MR number" as it is. */
export const inSentence = (label: string) =>
  /^[A-Z][A-Z]/.test(label) ? label : label.replace(/^./, (c) => c.toLowerCase());

/** An empty form for one person. */
export const blank = (fields: RegisterField[]): Record<string, string> =>
  Object.fromEntries(fields.map((f) => [f.id, '']));
