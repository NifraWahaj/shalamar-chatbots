import { MapPin } from 'lucide-react';

import { cn } from '@/lib/utils';

type Steps = { heading: string; steps: string[] };

/** The parts of a result message the families' web app shows. */
export type ResultMessage = {
  colour?: string | null;
  header?: string | null;
  action?: string | null;
  cautious?: boolean | null;
  home_care?: Steps | null;
  advice?: { heading: string; signs: string[] } | null;
  follow_up?: { lines: string[] } | null;
  // The agreed layout (rulebook `result`): present on results given since it was agreed.
  todo?: string[] | null;
  why?: { heading: string; items: string[] } | null;
  on_the_way?: Steps | null;
  go_now?: string | null;
  footer?: string | null;
  // Shalamar on a map: sent after the result as its own message, as on WhatsApp.
  location?: Place | null;
};

export type Place = { latitude: number; longitude: number; name: string; address: string };

const RESULT_TONE: Record<string, string> = {
  pink: 'border-s-[#d92d20] bg-[#fef3f2]',
  yellow: 'border-s-[#f79009] bg-[#fffaeb]',
  green: 'border-s-[#12b76a] bg-[#ecfdf3]',
};

function List({ heading, items, inline = false }: { heading: string; items: string[]; inline?: boolean }) {
  if (items.length === 0) return null;
  // "Why" and "On the way" with one item: on one line, as on WhatsApp ("Why: ...").
  if (inline && items.length === 1)
    return (
      <p className="mt-2">
        <span className="font-semibold">{heading}</span> {items[0]}
      </p>
    );
  return (
    <>
      <p className="mt-2 font-semibold">{heading}</p>
      <ul className="list-disc ps-5">
        {items.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
    </>
  );
}

/** The chatbot's result: what to do, coloured by how urgent it is, with the advice under it. */
export function ResultCard({
  r,
  className,
  cautiousNote = 'Some questions could not be answered, so this advice is cautious on purpose.',
  level = 3,
}: {
  r: ResultMessage;
  className?: string;
  /** Its heading's level in the page around it. */
  level?: 2 | 3;
  /** The note for a cautious result, in the family's language. */
  cautiousNote?: string;
}) {
  const header = r.header ?? '';
  // With a pin, the address and map-link lines go: the pin carries both (as on WhatsApp).
  const place = r.location;
  const action = (r.action ?? '')
    .split('\n')
    .filter((ln) => !place || (!ln.includes(place.address) && !ln.startsWith('https://')))
    .join('\n');
  const agreed = Boolean(r.footer);
  const contacts = <p className="mt-2 whitespace-pre-line">{action}</p>;
  const Heading = level === 2 ? 'h2' : 'h3';
  return (
    <div
      dir="auto"
      className={cn(
        'max-w-[85%] rounded-lg border-s-4 px-3 py-2 text-[13.5px] shadow-sm',
        RESULT_TONE[r.colour ?? ''] ?? 'bg-white',
        className,
      )}
    >
      <Heading className="font-bold">{header}</Heading>
      {agreed
        ? r.todo?.map((t) => (
            <p key={t} className="mt-1">
              {t}
            </p>
          ))
        : !action.toLowerCase().startsWith(header.toLowerCase()) && (
            <p className="mt-1 whitespace-pre-line">{action}</p>
          )}
      {r.why && <List heading={r.why.heading} items={r.why.items} inline />}
      {r.cautious && <p className="text-muted-foreground mt-1 text-xs">{cautiousNote}</p>}
      {r.home_care && <List heading={r.home_care.heading} items={r.home_care.steps} />}
      {r.advice && <List heading={r.advice.heading} items={r.advice.signs} />}
      {r.follow_up?.lines.map((l) => (
        <p key={l} className="mt-1">
          {l}
        </p>
      ))}
      {agreed && action && contacts}
      {r.on_the_way && <List heading={r.on_the_way.heading} items={r.on_the_way.steps} inline />}
      {r.go_now && <p className="mt-2 font-bold">{r.go_now}</p>}
      {r.footer && <p className="text-muted-foreground mt-2 text-xs">{r.footer}</p>}
    </div>
  );
}

/** Shalamar on a map, after an emergency or clinic-today result: opens directions. */
export function LocationCard({ place, className }: { place: Place; className?: string }) {
  const href = `https://www.google.com/maps/search/?api=1&query=${place.latitude},${place.longitude}`;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        'flex max-w-[85%] items-start gap-2 rounded-lg bg-white px-3 py-2 text-[13.5px] shadow-sm hover:bg-[#f7f7f7]',
        className,
      )}
    >
      <MapPin aria-hidden className="mt-0.5 size-5 shrink-0 text-[#d92d20]" />
      <span>
        <span className="block font-semibold text-[#2e6b4f] underline">{place.name}</span>
        <span className="block">{place.address}</span>
      </span>
    </a>
  );
}
