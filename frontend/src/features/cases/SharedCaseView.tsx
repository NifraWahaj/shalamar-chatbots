import { lazy, Suspense, useState } from 'react';

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useProgrammeChart, type CaseSummary, type SharedCase } from './api';
import { AssignmentBar } from './AssignmentBar';
import { Message } from './ChatMessage';
import { LOOK } from './colours';
import { DoctorBox } from './DoctorBox';
import { QuestionHelpButton } from './QuestionHelp';
import { Reason } from './Reason';
import { StopControls } from './StopControls';
import { WithdrawControl } from './WithdrawControl';

// Fetched when first shown: the drawing is most of its size.
const PathPane = lazy(async () => ({ default: (await import('@/features/path/PathPane')).PathPane }));

/**
 * Another programme's case, as its chatbot gives it (src/shalamar/cases.py): who and what it came
 * to, what staff can do about it (the same actions as any case), what the chatbot decided and why,
 * the conversation, and the path it took if the chatbot declares one.
 */
export function SharedCaseView({
  c,
  detail,
  tab,
  onTab,
}: {
  c: CaseSummary;
  detail: SharedCase;
  tab: string;
  onTab: (tab: string) => void;
}) {
  const [choosing, setChoosing] = useState(false);
  return (
    <div className="grid gap-3">
      <div className="bg-card grid gap-2 rounded-xl border p-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              detail.outcome ? LOOK[detail.outcome.colour].pill : 'bg-muted text-muted-foreground',
            )}
          >
            {detail.outcome?.label ?? (detail.state === 'open' ? 'In progress' : 'No outcome')}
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
      {detail.route ? (
        <Tabs value={tab === 'path' ? 'path' : 'chat'} onValueChange={(t) => onTab(t === 'path' ? t : '')}>
          <TabsList>
            <TabsTrigger value="chat">Conversation</TabsTrigger>
            <TabsTrigger value="path">Path</TabsTrigger>
          </TabsList>
          <TabsContent value="chat">
            <Conversation c={c} detail={detail} />
          </TabsContent>
          <TabsContent value="path">
            <Suspense fallback={<p className="text-muted-foreground text-[13px]">Loading…</p>}>
              <Path detail={detail} route={detail.route} />
            </Suspense>
          </TabsContent>
        </Tabs>
      ) : (
        <Conversation c={c} detail={detail} />
      )}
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

/** The conversation as the family had it, with the reasons for the result beside it. */
function Conversation({ c, detail }: { c: CaseSummary; detail: SharedCase }) {
  return (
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
  );
}

/** The way this case went through its chatbot's chart. */
function Path({ detail, route }: { detail: SharedCase; route: NonNullable<SharedCase['route']> }) {
  const chart = useProgrammeChart(detail.programme);
  const way = { ...route, finished: detail.state === 'finished', outcome: detail.outcome?.id ?? null };
  return <PathPane chart={chart} path={way} help={detail.questions} />;
}
