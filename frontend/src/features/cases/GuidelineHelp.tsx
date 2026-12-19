import { HelpCircleIcon } from 'lucide-react';

import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';

import { useGuidelineHelp, type GuidelineHelp } from './api';

const BOOKLET = '/guideline/imnci-2019.pdf';
const COLOUR_NAME: Record<string, string> = { pink: 'Emergency', yellow: 'Seen today', green: 'Home care' };
const DOT: Record<string, string> = { pink: 'bg-[#d92d20]', yellow: 'bg-[#f79009]', green: 'bg-[#12b76a]' };

/** Where a question comes from: what it records, the rules that use it, and the booklet's pages. */
export function HelpContent({ help, compact = false }: { help: GuidelineHelp; compact?: boolean }) {
  return (
    <div className="text-[12.5px]">
      {!compact && <p className="mb-1.5 font-semibold">{help.question}</p>}
      {help.records && (
        <p className="mb-1">
          <span className="text-muted-foreground">Records</span> {help.records}
        </p>
      )}
      {help.who && <p className="text-muted-foreground mb-1">{help.who}</p>}
      <p className="text-muted-foreground mt-2 mb-1 text-[11px] font-bold tracking-wider uppercase">
        Used by
      </p>
      <ul className="grid gap-1.5">
        {help.rules.map((r) => (
          <li key={r.name} className="grid grid-cols-[10px_1fr_auto] items-start gap-2">
            <span
              aria-hidden="true"
              className={cn('mt-1 size-2 rounded-full', r.colour ? DOT[r.colour] : 'border border-gray-400')}
            />
            <div>
              <b>{r.name}</b>
              {r.colour && <span className="text-muted-foreground ml-1">{COLOUR_NAME[r.colour]}</span>}
              <div className="text-muted-foreground">{r.source}</div>
            </div>
            {r.page != null && (
              <a
                className="text-primary underline underline-offset-2 hover:no-underline"
                target="_blank"
                rel="noreferrer"
                href={`${BOOKLET}#page=${String(r.page)}`}
              >
                p.{r.page}
              </a>
            )}
          </li>
        ))}
      </ul>
      {help.pages.length > 0 && (
        <p className="text-muted-foreground mt-2 border-t pt-2">
          Open the Pakistan IMNCI chart booklet (2019):{' '}
          {help.pages.map((p, i) => (
            <span key={p}>
              {i > 0 && ' · '}
              <a
                className="text-primary underline underline-offset-2 hover:no-underline"
                target="_blank"
                rel="noreferrer"
                href={`${BOOKLET}#page=${String(p)}`}
              >
                page {p}
              </a>
            </span>
          ))}
        </p>
      )}
    </div>
  );
}

/** The "?" beside a question in the conversation. */
export function HelpButton({ sign }: { sign: string }) {
  const help = useGuidelineHelp();
  const h = help.data?.[sign];
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="text-muted-foreground hover:text-primary mt-1 self-start"
          aria-label="Where this question comes from"
          title="Where this question comes from"
        >
          <HelpCircleIcon className="size-4" />
        </button>
      </PopoverTrigger>
      <PopoverContent
        side="right"
        align="start"
        aria-label="Where this question comes from"
        className="max-h-[70vh] w-[380px] max-w-[calc(100vw-1rem)] overflow-y-auto"
      >
        <p className="mb-2 font-semibold">Where this question comes from</p>
        {h ? (
          <HelpContent help={h} />
        ) : (
          <p className="text-muted-foreground text-xs">No guideline information for this question.</p>
        )}
      </PopoverContent>
    </Popover>
  );
}
