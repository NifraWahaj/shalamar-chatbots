import type { Schemas } from '@/api/client';

export type Colour = Schemas['Outcome']['colour'];

type Look = {
  dot: string;
  tag: string;
  pill: string;
  /** The pill as a button that is picked. */
  chosen: string;
  card: string;
  /** On the Path tab: a result's edge, one that was found, and an outcome's box. */
  edge: string;
  found: string;
  tier: string;
};

/**
 * How each outcome colour looks, most urgent first, and the only place that says so. The colours
 * themselves are the platform's (`Colour` in src/shalamar/plug.py); a test checks that the two
 * are in step. Red is an emergency, and only that.
 */
export const LOOK: Record<Colour, Look> = {
  red: {
    dot: 'bg-[#d92d20]',
    tag: 'bg-[#fdecec] text-[#c62828]',
    pill: 'bg-[#c62828] text-white',
    chosen: 'bg-[#c62828] text-white hover:bg-[#c62828]/90 hover:text-white',
    card: 'border-l-[#d92d20] bg-[#fef3f2]',
    edge: 'border-l-[#c62828]',
    found: 'bg-[#fdecec]',
    tier: 'text-[#c62828] border-[#f3b4b4]',
  },
  orange: {
    dot: 'bg-[#e8590c]',
    tag: 'bg-[#ffe8d9] text-[#a63c06]',
    pill: 'bg-[#c2490a] text-white',
    chosen: 'bg-[#c2490a] text-white hover:bg-[#c2490a]/90 hover:text-white',
    card: 'border-l-[#e8590c] bg-[#fff4ed]',
    edge: 'border-l-[#c2490a]',
    found: 'bg-[#ffe8d9]',
    tier: 'text-[#a63c06] border-[#f7bf9e]',
  },
  yellow: {
    dot: 'bg-[#f79009]',
    tag: 'bg-[#fff6db] text-[#9a6b00]',
    pill: 'bg-[#dc8a06] text-white',
    chosen: 'bg-[#dc8a06] text-white hover:bg-[#dc8a06]/90 hover:text-white',
    card: 'border-l-[#f79009] bg-[#fffaeb]',
    edge: 'border-l-[#dc8a06]',
    found: 'bg-[#fff6db]',
    tier: 'text-[#9a6b00] border-[#f0d27a]',
  },
  green: {
    dot: 'bg-[#12b76a]',
    tag: 'bg-[#e8f5e9] text-[#2e7d32]',
    pill: 'bg-[#2e7d32] text-white',
    chosen: 'bg-[#2e7d32] text-white hover:bg-[#2e7d32]/90 hover:text-white',
    card: 'border-l-[#12b76a] bg-[#ecfdf3]',
    edge: 'border-l-[#2e7d32]',
    found: 'bg-[#e8f5e9]',
    tier: 'text-[#2e7d32] border-[#a5d6a7]',
  },
  blue: {
    dot: 'bg-[#0284c7]',
    tag: 'bg-[#e0f2fe] text-[#075985]',
    pill: 'bg-[#0369a1] text-white',
    chosen: 'bg-[#0369a1] text-white hover:bg-[#0369a1]/90 hover:text-white',
    card: 'border-l-[#0284c7] bg-[#f0f9ff]',
    edge: 'border-l-[#0369a1]',
    found: 'bg-[#e0f2fe]',
    tier: 'text-[#075985] border-[#93cdf0]',
  },
};

export const COLOURS = Object.keys(LOOK) as Colour[];

/** 0 is the most urgent; a case with no outcome comes last. */
export const urgency = (colour: Colour | undefined) => (colour ? COLOURS.indexOf(colour) : COLOURS.length);
