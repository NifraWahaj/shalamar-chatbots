import type { Schemas } from '@/api/client';

export type Colour = Schemas['Outcome']['colour'];

/**
 * How each outcome colour looks, most urgent first, and the only place that says so. The colours
 * themselves are the platform's (`Colour` in src/shalamar/plug.py); a test checks that the two
 * are in step. Red is an emergency, and only that.
 */
export const LOOK: Record<Colour, { dot: string; tag: string; pill: string; card: string }> = {
  red: {
    dot: 'bg-[#d92d20]',
    tag: 'bg-[#fdecec] text-[#c62828]',
    pill: 'bg-[#c62828] text-white',
    card: 'border-l-[#d92d20] bg-[#fef3f2]',
  },
  orange: {
    dot: 'bg-[#e8590c]',
    tag: 'bg-[#ffe8d9] text-[#a63c06]',
    pill: 'bg-[#c2490a] text-white',
    card: 'border-l-[#e8590c] bg-[#fff4ed]',
  },
  yellow: {
    dot: 'bg-[#f79009]',
    tag: 'bg-[#fff6db] text-[#9a6b00]',
    pill: 'bg-[#dc8a06] text-white',
    card: 'border-l-[#f79009] bg-[#fffaeb]',
  },
  green: {
    dot: 'bg-[#12b76a]',
    tag: 'bg-[#e8f5e9] text-[#2e7d32]',
    pill: 'bg-[#2e7d32] text-white',
    card: 'border-l-[#12b76a] bg-[#ecfdf3]',
  },
  blue: {
    dot: 'bg-[#0284c7]',
    tag: 'bg-[#e0f2fe] text-[#075985]',
    pill: 'bg-[#0369a1] text-white',
    card: 'border-l-[#0284c7] bg-[#f0f9ff]',
  },
};

export const COLOURS = Object.keys(LOOK) as Colour[];

/** 0 is the most urgent; a case with no outcome comes last. */
export const urgency = (colour: Colour | undefined) => (colour ? COLOURS.indexOf(colour) : COLOURS.length);
