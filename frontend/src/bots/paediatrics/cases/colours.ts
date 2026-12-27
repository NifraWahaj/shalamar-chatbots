import type { Colour } from '@/features/cases/colours';

/** The booklet's colours, which the Paediatrics rules and records keep, and the
 * platform's colour each is shown in. */
export type BookletColour = 'pink' | 'yellow' | 'green';
export const SHOWN_IN: Record<BookletColour, Colour> = { pink: 'red', yellow: 'yellow', green: 'green' };
/** The ids its outcomes are declared by (bots/paediatrics/src/shalamar_paediatrics/description.py). */
export const OUTCOME_OF: Record<BookletColour, string> = {
  pink: 'emergency',
  yellow: 'seen_today',
  green: 'home_care',
};
