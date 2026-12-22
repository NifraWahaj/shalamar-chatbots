import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import type { CaseSummary, DiabetesCase } from './api';
import { plural } from './logic';

const PILL: Record<number, string> = {
  4: 'bg-[#c62828] text-white',
  3: 'bg-[#dc8a06] text-white',
  2: 'bg-[#2e7d32] text-white',
  1: 'bg-[#2e7d32] text-white',
};

type Props = { c: CaseSummary; d: DiabetesCase };

/**
 * One diabetes check: who it is about (full name and MR number, on this page only), the outcome
 * as the diabetes chatbot's tier with the rule that decided it, and the conversation. The IMNCI
 * tools (path, guideline help, medicine, check-ins, study) are paediatric and not shown here.
 */
export function DiabetesCaseView({ c, d }: Props) {
  const done = d.state === 'complete';
  return (
    <div className="grid gap-3">
      <div className="bg-card grid gap-2 rounded-xl border p-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              done && d.tier ? PILL[d.tier] : 'bg-muted text-muted-foreground',
            )}
          >
            {done
              ? d.tier
                ? d.tier_label
                : 'No matching rule'
              : `In progress · ${plural(c.answers, 'answer')}`}
          </span>
          <span className="min-w-0 flex-1 text-[13px]">
            <b className="text-sm">{d.patient.name}</b>
            <span className="text-muted-foreground">
              {` (${d.case_number}) · Diabetes · ${d.patient.mr ?? 'not registered'} · ${d.patient.who} · ${when(d.started_at ?? '', '')}`}
            </span>
          </span>
        </div>
        {done && (
          <p className="text-muted-foreground text-[13px]">
            Decided by rule <b className="text-foreground">{d.rule_id ?? 'none'}</b>
            {d.reason_code && ` (${d.reason_code.replaceAll('_', ' ')})`}, diabetes rules Revision 2.
          </p>
        )}
        {d.needs_review && (
          <p role="status" className="text-destructive text-[13px] font-semibold">
            The diabetes chatbot could not decide this one and asks for a clinician to review it.
          </p>
        )}
        {d.decisions.length > 1 && (
          <p className="text-muted-foreground text-xs">
            Outcome changed during the check:{' '}
            {d.decisions.map((x) => x.tier_label || 'no matching rule').join(' → ')}
          </p>
        )}
      </div>
      <section aria-label="Conversation" className="grid gap-2 rounded-xl bg-[#efeae2] p-3">
        {d.chat.map((m, i) =>
          m.direction === 'in' ? (
            <div key={i} className="flex flex-col items-start">
              <div className="max-w-[78%] rounded-lg bg-white px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm">
                {m.text}
              </div>
            </div>
          ) : (
            <div key={i} className="flex flex-col items-end">
              <div className="max-w-[78%] rounded-lg bg-[#d9fdd3] px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm">
                {m.text}
                {m.options.length > 0 && (
                  <ol className="text-muted-foreground mt-1 list-decimal pl-5 text-[12.5px]">
                    {m.options.map((o) => (
                      <li key={o}>{o}</li>
                    ))}
                  </ol>
                )}
              </div>
              {m.at && <small className="text-muted-foreground text-[11px]">{when(m.at)}</small>}
            </div>
          ),
        )}
      </section>
    </div>
  );
}
