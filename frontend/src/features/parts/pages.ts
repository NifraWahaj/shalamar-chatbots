import type { ComponentType } from 'react';

import type { CasePageProps } from '@/features/cases/pages';
import type { Lesson } from '@/features/help/content';
import type { SectionProps } from '@/features/registry/sections';

/** What a chatbot's own part is given: the plain data its `staff_part` gave, and, where this account
 * may do something on it, a way to send to its `staff_act` (what it answers is then shown). */
export type PartProps<T = Record<string, unknown>> = {
  data: T;
  act?: (sent: Record<string, unknown>) => Promise<Record<string, unknown>>;
  /** Something sent is still on its way. */
  busy: boolean;
};

/**
 * What a chatbot adds to the staff pages: the default export of src/bots/<programme>/index.ts, all of
 * it optional. Found by its folder's name; nothing outside the folder lists it.
 */
export type BotPages = {
  /** Its own view of one of its cases (else the shared one, features/cases/SharedCaseView.tsx). */
  casePage?: ComponentType<CasePageProps>;
  /** Its own part of a number's page in the Patient Registry (else features/registry/PeopleSection.tsx). */
  registrySection?: ComponentType<SectionProps>;
  /** Its lessons on the Help page, under its name; each id starts with its programme. */
  help?: Lesson[];
  /** How each part it declares (plug.Part) looks, by the part's id. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- each part knows the shape of its own data
  parts?: Record<string, ComponentType<PartProps<any>>>;
};
