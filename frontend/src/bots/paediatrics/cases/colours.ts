import type { Colour } from '@/features/cases/colours';

/** The booklet's colours, which the children's rules and records keep: what staff read for each, and
 * the platform's colour it is shown in. */
export type BookletColour = 'pink' | 'yellow' | 'green';
export const OUTCOME_NAME: Record<BookletColour, string> = {
  pink: 'Emergency',
  yellow: 'Seen today',
  green: 'Home care',
};
export const SHOWN_IN: Record<BookletColour, Colour> = { pink: 'red', yellow: 'yellow', green: 'green' };
