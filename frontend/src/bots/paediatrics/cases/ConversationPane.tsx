import { Button } from '@/components/ui/button';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { Message } from '@/features/cases/ChatMessage';
import { DoctorBox } from '@/features/cases/DoctorBox';
import { plural } from '@/features/cases/logic';
import { Reason } from '@/features/cases/Reason';

import type { CaseDetail, CaseSummary } from './api';
import { SHOWN_IN } from './colours';
import { HelpButton } from './GuidelineHelp';

/** A doctor messaging the family directly (free text; the chatbot keeps running). */
const CHECKIN_STATUS: Record<string, string> = {
  scheduled: 'Due',
  sent: 'Sent, waiting for a reply',
  answered: 'Answered',
  staff_call: 'Phone the family',
  unanswered: 'No reply',
  cancelled: 'Withdrawn',
};
const CHECKIN_OUTCOME: Record<string, string> = {
  green: 'Improving',
  yellow: 'Not improving: seen today',
  pink: 'Emergency now',
};
const PILL: Record<string, string> = {
  pink: 'bg-[#fdecec] text-[#c62828]',
  yellow: 'bg-[#fff6db] text-[#9a6b00]',
  green: 'bg-[#e8f5e9] text-[#2e7d32]',
  pending: 'bg-muted text-muted-foreground',
};

function Heading({ children }: { children: string }) {
  return (
    <h2 className="text-muted-foreground mt-4 mb-1.5 text-[11px] font-bold tracking-wider uppercase first:mt-0">
      {children}
    </h2>
  );
}

/** The outcome, why (with the booklet page), and any check-in. */
function Summary({ path, onPath }: { path: CaseDetail; onPath: () => void }) {
  const s = path.story;
  return (
    <aside aria-label="Summary" className="bg-card self-start rounded-xl border p-3 text-[13px]">
      <div className={cn('rounded-lg px-3 py-2', PILL[path.finished ? path.outcome : 'pending'])}>
        <span className="block text-[11px] font-bold tracking-wider uppercase">
          {path.finished ? 'Outcome' : 'In progress'}
        </span>
        <b>{path.finished ? s.headline.text : `${plural(path.steps.length, 'answer')} so far`}</b>
      </div>

      <Heading>Why</Heading>
      {path.finished && s.reasons.length > 0 ? (
        s.reasons.map((r) => (
          <Reason key={r.title} title={r.title} text={r.text} colour={SHOWN_IN[r.colour]}>
            {r.page} · {r.clinical}
          </Reason>
        ))
      ) : (
        <p className="text-muted-foreground">
          {path.finished
            ? 'No signs requiring more than home care.'
            : `No outcome yet. ${plural(path.steps.length, 'answer')} so far.`}
        </p>
      )}
      {path.finished && s.cautious.length > 0 && (
        <>
          <Heading>Cautious</Heading>
          {s.cautious.map((r) => (
            <div key={r.title} className="bg-warning-bg mb-2 rounded-md px-2.5 py-1.5">
              <b>{r.title}</b>
              <p>{r.text}</p>
              <p className="text-muted-foreground text-xs">{r.page}</p>
            </div>
          ))}
        </>
      )}

      {path.checkins.length > 0 && (
        <>
          <Heading>Check-in</Heading>
          {path.checkins.map((k, i) => (
            <div key={i} className="mb-2 rounded-md border px-2.5 py-1.5">
              <b>{CHECKIN_STATUS[k.status] ?? k.status}</b>{' '}
              <span className="text-muted-foreground text-xs">
                {k.status === 'scheduled'
                  ? when(k.due_at)
                  : k.answered_at
                    ? when(k.answered_at)
                    : k.sent_at
                      ? when(k.sent_at)
                      : ''}
              </span>
              {k.outcome && (
                <div className={cn('my-1 inline-block rounded px-2 text-xs font-semibold', PILL[k.outcome])}>
                  {CHECKIN_OUTCOME[k.outcome]}
                </div>
              )}
              {k.note && <p className="text-muted-foreground text-xs">{k.note}</p>}
              {k.answers.length > 0 && (
                <ol className="mt-1 list-decimal pl-4 text-xs">
                  {k.answers.map((a, j) => (
                    <li key={j}>
                      {a.question} <b>{a.answer}</b>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          ))}
        </>
      )}

      <Button variant="link" className="mt-2 h-auto px-0" onClick={onPath}>
        See the full path →
      </Button>
    </aside>
  );
}

/** The conversation as the family had it, with a summary beside it. */
export function ConversationPane({
  c,
  path,
  onPath,
}: {
  c: CaseSummary;
  path: CaseDetail;
  onPath: () => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div>
        <div role="log" aria-label="Conversation" className="space-y-1.5 rounded-xl bg-[#efeae2] p-3">
          {path.chat.length ? (
            path.chat.map((m, i) => (
              <Message key={i} m={m} help={m.question && <HelpButton sign={m.question} />} />
            ))
          ) : (
            <p className="text-muted-foreground p-4 text-center">
              No messages recorded for this conversation.
            </p>
          )}
        </div>
        <DoctorBox c={c} />
      </div>
      <Summary path={path} onPath={onPath} />
    </div>
  );
}
