import { useState } from 'react';

import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { type CaseSummary, type SharedCase } from './api';
import { AssignmentBar } from './AssignmentBar';
import { DoctorBox } from './DoctorBox';
import { StopControls } from './StopControls';
import { WithdrawControl } from './WithdrawControl';

const PILL: Record<string, string> = {
  pink: 'bg-[#c62828] text-white',
  yellow: 'bg-[#dc8a06] text-white',
  green: 'bg-[#2e7d32] text-white',
};

const WHO: Record<SharedCase['conversation'][number]['who'], string> = {
  family: 'Family',
  chatbot: 'Chatbot',
  staff: 'Shalamar staff',
};

/**
 * Another programme's case, as its chatbot gives it (src/shalamar/cases.py): who and what it came
 * to, what staff can do about it (the same actions as any case), what the chatbot decided and why,
 * and the conversation.
 */
export function SharedCaseView({ c, detail }: { c: CaseSummary; detail: SharedCase }) {
  const [choosing, setChoosing] = useState(false);
  return (
    <div className="grid gap-3">
      <div className="bg-card grid gap-2 rounded-xl border p-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              detail.colour ? PILL[detail.colour] : 'bg-muted text-muted-foreground',
            )}
          >
            {detail.outcome_label ?? (detail.state === 'open' ? 'In progress' : 'No outcome')}
          </span>
          <span className="min-w-0 flex-1 text-[13px]">
            <b className="text-sm">{detail.patient.name}</b>
            <span className="text-muted-foreground"> ({detail.case_number})</span>
            <span className="text-muted-foreground">
              {` · ${detail.programme_name} · ${detail.patient.who} · ${when(detail.started_at, '')}`}
            </span>
          </span>
        </div>
        {detail.can_stop && <StopControls c={c} choosing={choosing} onChoosing={setChoosing} />}
        <WithdrawControl c={c} />
      </div>
      <AssignmentBar caseId={c.id} />
      {detail.sections.map((s) => (
        <section key={s.heading} aria-label={s.heading} className="bg-card rounded-xl border p-3 text-[13px]">
          <b className="block">{s.heading}</b>
          <ul className="mt-1 list-disc pl-5">
            {s.lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      ))}
      <section aria-label="Conversation" className="bg-card grid gap-2 rounded-xl border p-3 text-[13px]">
        <b>Conversation</b>
        {detail.conversation.length === 0 && <span className="text-muted-foreground">No messages.</span>}
        {detail.conversation.map((m, i) => (
          <div
            key={`${m.at}-${String(i)}`}
            className={cn('rounded-lg px-3 py-2', m.who === 'family' ? 'bg-muted' : 'bg-primary/5')}
          >
            <span className="text-muted-foreground block text-[11px]">
              {WHO[m.who]} · {when(m.at, '')}
            </span>
            <span className="whitespace-pre-wrap">{m.text}</span>
          </div>
        ))}
      </section>
      <DoctorBox c={c} />
    </div>
  );
}
