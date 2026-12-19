import type { Schemas } from '@/api/client';

/**
 * Response objects with every field the server always sends (null where it has nothing),
 * so a test only names what it is about.
 */
export const option = (label: string, id: string | null = null): Schemas['Option'] => ({
  id,
  label,
  description: null,
});

export const chatData = (extra: Partial<Schemas['ChatData']> = {}): Schemas['ChatData'] => ({
  options: null,
  image: null,
  by: null,
  colour: null,
  header: null,
  action: null,
  ...extra,
});

export const chatMessage = (
  extra: Partial<Schemas['ChatMessage']> & Pick<Schemas['ChatMessage'], 'direction'>,
): Schemas['ChatMessage'] => ({
  kind: '',
  text: '',
  at: null,
  sign: null,
  notes: [],
  data: null,
  ...extra,
});

export const step = (
  extra: Partial<Schemas['PathStep']> & Pick<Schemas['PathStep'], 'sign' | 'answer'>,
): Schemas['PathStep'] => ({
  question: '',
  present: null,
  unsure: false,
  how: '',
  quote: '',
  at: null,
  changed_from: null,
  ...extra,
});

export const checkin = (status: string, outcome: string | null = null): Schemas['CaseCheckin'] => ({
  status,
  outcome,
  due_at: null,
  note: '',
});
