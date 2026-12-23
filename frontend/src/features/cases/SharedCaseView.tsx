import { lazy, Suspense } from 'react';

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useProgrammeChart, type CaseSummary, type SharedCase } from './api';
import { AssignmentBar } from './AssignmentBar';
import { Message } from './ChatMessage';
import { CaseHeader } from './CaseHeader';
import { Checkins } from './Checkins';
import { LOOK } from './colours';
import { DoctorBox } from './DoctorBox';
import { MedicineBar } from './MedicineBar';
import { StudyBar } from './StudyBar';
import type { CasePageProps } from './pages';
import { QuestionHelpButton } from './QuestionHelp';
import { Reason } from './Reason';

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
  family,
  tab,
  onTab,
  onOpen,
}: Omit<CasePageProps, 'detail'> & { detail: SharedCase }) {
  return (
    <div className="grid gap-3">
      <CaseHeader
        c={c}
        family={family}
        onOpen={onOpen}
        canStop={detail.can_stop}
        canCheckIn={detail.can_check_in}
        outcome={
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              detail.outcome ? LOOK[detail.outcome.colour].pill : 'bg-muted text-muted-foreground',
            )}
          >
            {detail.outcome?.label ?? (detail.state === 'open' ? 'In progress' : 'No outcome')}
          </span>
        }
        about={
          <>
            <b className="text-sm">{detail.patient.name}</b>
            <span className="text-muted-foreground"> ({detail.case_number})</span>
            <span className="text-muted-foreground">
              {` · ${detail.programme_name} · ${detail.patient.who} · ${when(detail.started_at, '')}`}
              {detail.rules_version && (
                <span title="The rules this case was answered with">{` · Rules ${detail.rules_version}`}</span>
              )}
            </span>
          </>
        }
      />
      <AssignmentBar caseId={c.id} />
      {detail.reminders && <MedicineBar caseId={c.id} />}
      {detail.study && <StudyBar caseId={c.id} />}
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

const HEADING = 'text-muted-foreground mb-1.5 text-[11px] font-bold tracking-wider uppercase';

/** Why the chatbot came to its outcome (each reason, and where its rule is written), then its check-ins. */
function Summary({ reasons, checkins }: Pick<SharedCase, 'reasons' | 'checkins'>) {
  return (
    <aside aria-label="Summary" className="bg-card self-start rounded-xl border p-3 text-[13px]">
      {reasons.length > 0 && <h2 className={HEADING}>Why</h2>}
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
      {checkins.length > 0 && <h2 className={cn(HEADING, reasons.length > 0 && 'mt-4')}>Check-in</h2>}
      <Checkins checkins={checkins} />
    </aside>
  );
}

/** The conversation as the family had it, with the reasons for the result and the check-ins beside it. */
function Conversation({ c, detail }: { c: CaseSummary; detail: SharedCase }) {
  const beside = detail.reasons.length > 0 || detail.checkins.length > 0;
  return (
    <div className={cn('grid gap-4', beside && 'lg:grid-cols-[minmax(0,1fr)_340px]')}>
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
      {beside && <Summary reasons={detail.reasons} checkins={detail.checkins} />}
    </div>
  );
}

/** The way this case went through its chatbot's chart. */
function Path({ detail, route }: { detail: SharedCase; route: NonNullable<SharedCase['route']> }) {
  const chart = useProgrammeChart(detail.programme);
  const way = { ...route, finished: detail.state === 'finished', outcome: detail.outcome?.id ?? null };
  return <PathPane chart={chart} path={way} help={detail.questions} />;
}
