import { HelpCircleIcon } from 'lucide-react';

import type { Schemas } from '@/api/client';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { cn } from '@/lib/utils';

type QuestionHelp = Schemas['QuestionHelp'];

const DOT: Record<string, string> = { pink: 'bg-[#d92d20]', yellow: 'bg-[#f79009]', green: 'bg-[#12b76a]' };

/** Where a question comes from: what it records, the rules that use it, and the pages they are on. */
export function HelpContent({ help, compact = false }: { help: QuestionHelp; compact?: boolean }) {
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
              {r.outcome && <span className="text-muted-foreground ml-1">{r.outcome}</span>}
              <div className="text-muted-foreground">{r.source}</div>
            </div>
            {r.link && (
              <a
                className="text-primary underline underline-offset-2 hover:no-underline"
                target="_blank"
                rel="noreferrer"
                href={r.link}
              >
                p.{r.page}
              </a>
            )}
          </li>
        ))}
      </ul>
      {help.documents.map((d) => (
        <p key={d.name} className="text-muted-foreground mt-2 border-t pt-2">
          Open the {d.name}:{' '}
          {d.pages.map((p, i) => (
            <span key={p.page}>
              {i > 0 && ' · '}
              <a
                className="text-primary underline underline-offset-2 hover:no-underline"
                target="_blank"
                rel="noreferrer"
                href={p.link}
              >
                page {p.page}
              </a>
            </span>
          ))}
        </p>
      ))}
    </div>
  );
}

/** The "?" beside a question in the conversation. */
export function QuestionHelpButton({ help }: { help: QuestionHelp | undefined }) {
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
        {help ? (
          <HelpContent help={help} />
        ) : (
          <p className="text-muted-foreground text-xs">No guideline information for this question.</p>
        )}
      </PopoverContent>
    </Popover>
  );
}
