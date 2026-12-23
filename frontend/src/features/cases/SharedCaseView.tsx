import { useState } from 'react';

import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { type CaseSummary, type SharedCase } from './api';
import { AssignmentBar } from './AssignmentBar';
import { Message } from './ChatMessage';
import { DoctorBox } from './DoctorBox';
import { QuestionHelpButton } from './QuestionHelp';
import { Reason } from './Reason';
import { StopControls } from './StopControls';
import { WithdrawControl } from './WithdrawControl';

const PILL: Record<string, string> = {
  pink: 'bg-[#c62828] text-white',
  yellow: 'bg-[#dc8a06] text-white',
  green: 'bg-[#2e7d32] text-white',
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
              {detail.rules_version && (
                <span title="The rules this case was answered with">{` · Rules ${detail.rules_version}`}</span>
              )}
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
      <div className={cn('grid gap-4', detail.reasons.length > 0 && 'lg:grid-cols-[minmax(0,1fr)_340px]')}>
        <div>
          <div role="log" aria-label="Conversation" className="space-y-1.5 rounded-xl bg-[#efeae2] p-3">
            {detail.conversation.length === 0 && (
              <p className="text-muted-foreground p-4 text-center">
                No messages recorded for this conversation.
              </p>
            )}
            {detail.conversation.map((m, i) => (
              <Message
                key={i}
                m={m}
                help={
                  m.question &&
                  detail.questions[m.question] && <QuestionHelpButton help={detail.questions[m.question]} />
                }
              />
            ))}
          </div>
          <DoctorBox c={c} />
        </div>
        {detail.reasons.length > 0 && <Why reasons={detail.reasons} />}
      </div>
    </div>
  );
}

/** Why the chatbot came to its outcome: each reason, and where its rule is written. */
function Why({ reasons }: { reasons: SharedCase['reasons'] }) {
  return (
    <aside aria-label="Why" className="bg-card self-start rounded-xl border p-3 text-[13px]">
      <h2 className="text-muted-foreground mb-1.5 text-[11px] font-bold tracking-wider uppercase">Why</h2>
      {reasons.map((r, i) => (
        <Reason key={i} title={r.title} text={r.text} colour={r.colour}>
          {r.source}
          {r.link && r.page != null && (
            <>
              {' · '}
              <a
                className="text-primary underline underline-offset-2 hover:no-underline"
                target="_blank"
                rel="noreferrer"
                href={r.link}
              >
                page {r.page}
              </a>
            </>
          )}
        </Reason>
      ))}
    </aside>
  );
}
