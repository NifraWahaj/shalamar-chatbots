import { useState, type SubmitEventHandler } from 'react';

import { VisualAid } from '@/components/chat/VisualAid';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useDoctorEnd, useDoctorMessage, type CaseDetail, type CaseSummary, type ChatMessage } from './api';
import { HelpButton } from './GuidelineHelp';
import { plural } from './logic';

const CARD: Record<string, string> = {
  pink: 'border-l-[#d92d20] bg-[#fef3f2]',
  yellow: 'border-l-[#f79009] bg-[#fffaeb]',
  green: 'border-l-[#12b76a] bg-[#ecfdf3]',
};
const NOTE_WHO: Record<string, string> = { doctor: 'To the doctor' };

function Message({ m }: { m: ChatMessage }) {
  if (m.direction === 'in') {
    return (
      <div className="flex flex-col items-start gap-1">
        <div className="max-w-[78%] rounded-lg bg-white px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm">
          {m.text}
        </div>
        {m.notes.map((n, i) => (
          <div
            key={i}
            className={cn(
              'max-w-[78%] rounded-md px-2 py-0.5 text-[12px]',
              n.kind === 'model' ? 'bg-[#eef4ff] text-[#1d4ed8]' : 'bg-secondary text-secondary-foreground',
            )}
          >
            <span className="font-semibold">{NOTE_WHO[n.kind] ?? 'Answer'}</span> {n.label}: <b>{n.value}</b>
            {n.quote && <span className="text-muted-foreground"> from “{n.quote}”</span>}
          </div>
        ))}
      </div>
    );
  }
  if (m.kind === 'section') {
    return (
      <div className="my-2 text-center">
        <span className="text-muted-foreground rounded-md bg-white/80 px-2.5 py-0.5 text-xs">{m.text}</span>
      </div>
    );
  }
  const d = m.data;
  if (m.kind === 'result') {
    const header = d?.header ?? '';
    const action = d?.action ?? '';
    return (
      <div className="flex justify-end">
        <div
          className={cn(
            'max-w-[78%] rounded-lg border-l-4 px-3 py-2 text-[13.5px] shadow-sm',
            CARD[d?.colour ?? ''] ?? 'bg-white',
          )}
        >
          <b>{header}</b>
          {action && !action.toLowerCase().startsWith(header.toLowerCase()) && (
            <div className="whitespace-pre-line">{action}</div>
          )}
        </div>
      </div>
    );
  }
  const staff = m.kind === 'staff' || m.kind === 'doctor';
  return (
    <div className="flex items-start justify-end gap-1.5">
      <div
        className={cn(
          'max-w-[78%] rounded-lg px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm',
          staff ? 'border-l-4 border-l-[#7c3aed] bg-[#f5f3ff]' : 'bg-[#d9fdd3]',
          m.kind === 'note' && 'text-muted-foreground italic',
        )}
      >
        {staff && (
          <span className="block text-[11px] font-semibold text-[#6d28d9]">
            {m.kind === 'doctor' ? `${d?.by ?? 'Doctor'}, to the family` : 'Shalamar staff'}
          </span>
        )}
        {d?.image && <VisualAid src={`/media/${d.image}`} className="mb-1 max-w-[220px] rounded" />}
        {m.kind === 'doctor'
          ? m.text.replace(/^(.*?, Shalamar|Shalamar Hospital|شالامار ہسپتال): /, '')
          : m.text}
        {d?.options && (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {d.options.map((o, i) => (
              <span
                key={i}
                className="text-primary rounded-full border border-[#b7dccb] bg-white px-2 py-0.5 text-[12px]"
              >
                {o.label}
              </span>
            ))}
          </div>
        )}
      </div>
      {m.sign && <HelpButton sign={m.sign} />}
    </div>
  );
}

/** A doctor messaging the family directly (free text; the chatbot keeps running). */
export function DoctorBox({ c }: { c: CaseSummary }) {
  const me = useCurrentUser();
  const send = useDoctorMessage(c.id);
  const end = useDoctorEnd(c.id);
  const [text, setText] = useState('');
  // While a doctor is talking, the chatbot is silent for 15 minutes after their last message.
  const talking = c.doctor != null && new Date(c.doctor.until) > new Date();
  if (!me.capabilities.act_on_cases) return null;
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    send.mutate(text, { onSuccess: () => setText('') });
  };
  return (
    <form onSubmit={submit} className="bg-card mt-3 rounded-xl border p-3">
      <b className="block">Message the family</b>
      <span className="text-muted-foreground block text-xs">
        Sent on WhatsApp as “Shalamar Hospital”, without your name.
        {talking && ' The chatbot is paused while you talk; End chat hands the family back to it.'}
      </span>
      <Textarea
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Type a message to the family"
        aria-label="Message to the family"
        className="mt-2 bg-white"
      />
      <div className="mt-2 flex items-center gap-2">
        <Button type="submit" size="sm" disabled={send.isPending}>
          Send
        </Button>
        {talking && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={end.isPending}
            onClick={() => end.mutate()}
          >
            End chat
          </Button>
        )}
        {send.isError && (
          <span role="alert" className="text-destructive text-[13px]">
            {send.error.message}
          </span>
        )}
      </div>
    </form>
  );
}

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
          <div key={r.title} className={cn('mb-2 rounded-md border-l-4 px-2.5 py-1.5', CARD[r.colour] ?? '')}>
            <b>{r.title}</b>
            <p>{r.text}</p>
            <p className="text-muted-foreground text-xs">
              {r.page} · {r.clinical}
            </p>
          </div>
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
            path.chat.map((m, i) => <Message key={i} m={m} />)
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
