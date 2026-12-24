import { lazy, Suspense, useMemo, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ownOr } from '@/features/parts/own';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useProgrammeChart, type CaseSummary, type CaseDetail } from './api';
import { AssignmentBar } from './AssignmentBar';
import { Message } from './ChatMessage';
import { CaseHeader } from './CaseHeader';
import { Checkins } from './Checkins';
import { LOOK } from './colours';
import { DoctorBox } from './DoctorBox';
import { MedicineBar } from './MedicineBar';
import { StudyBar } from './StudyBar';
import type { CaseExtraProps, CasePageProps } from './pages';
import { QuestionHelpButton } from './QuestionHelp';
import { Reason } from './Reason';

// Fetched when first shown: the drawing is most of its size.
const PathPane = lazy(async () => ({ default: (await import('@/features/path/PathPane')).PathPane }));

// What a chatbot adds of its own under the top of the case (`caseExtra`); nothing for most.
const Extra = ownOr<CaseExtraProps>(
  (pages) => pages.caseExtra,
  () => null,
);

/**
 * A case, as its chatbot gives it (src/shalamar/cases.py): who and what it came
 * to, what staff can do about it (the same actions as any case), what the chatbot decided and why,
 * the conversation, and the path it took if the chatbot declares one.
 */
export function CaseView({ c, detail, family, tab, onTab, onOpen }: CasePageProps) {
  const result = resultOf(c, detail);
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
            {result}
          </span>
        }
        about={
          <>
            <b className="text-sm">{detail.patient.name}</b>
            <span className="text-muted-foreground"> ({detail.case_number})</span>
            {c.subject_note && `, ${c.subject_note}`}
            <span className="text-muted-foreground">
              {beside(c, detail)
                .map((words) => ` · ${words}`)
                .join('')}
              {detail.rules_version && (
                <span title="The rules this case was answered with">{` · Rules ${detail.rules_version}`}</span>
              )}
            </span>
          </>
        }
      >
        <Extra programme={c.programme} c={c} detail={detail} />
      </CaseHeader>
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
            <Conversation c={c} detail={detail} result={result} onPath={() => onTab('path')} />
          </TabsContent>
          <TabsContent value="path">
            <Suspense fallback={<p className="text-muted-foreground text-[13px]">Loading…</p>}>
              <Path detail={detail} route={detail.route} />
            </Suspense>
          </TabsContent>
        </Tabs>
      ) : (
        <Conversation c={c} detail={detail} result={result} />
      )}
    </div>
  );
}

/** What the case came to, in its chatbot's fuller words where it has them; or how far it has got. */
function resultOf(c: CaseSummary, detail: CaseDetail): string {
  if (detail.outcome) return detail.told || detail.outcome.label;
  return [detail.state === 'open' ? 'In progress' : 'No outcome', c.progress].filter(Boolean).join(' · ');
}

/** What is said beside the patient's name. */
function beside(c: CaseSummary, detail: CaseDetail): string[] {
  const { mr, who } = detail.patient;
  const number = `${c.relation ? `${c.relation} ` : ''}${who}`;
  return [mr, detail.programme_name, number, when(detail.started_at, ''), ...detail.about].filter(
    (words): words is string => Boolean(words),
  );
}

type Given = Pick<CaseDetail, 'outcome' | 'reasons' | 'cautious' | 'checkins'>;

/** What the case came to and why (each reason, and where its rule is written), what its chatbot only
 * treated as possible, and its check-ins. */
function Summary({
  outcome,
  reasons,
  cautious,
  checkins,
  result,
  onPath,
}: Given & { result: string; onPath?: () => void }) {
  return (
    <aside aria-label="Summary" className="bg-card self-start rounded-xl border p-3 text-[13px]">
      <div
        className={cn(
          'rounded-lg px-3 py-2',
          outcome ? LOOK[outcome.colour].tag : 'bg-muted text-muted-foreground',
        )}
      >
        <span className="block text-[11px] font-bold tracking-wider uppercase">Outcome</span>
        <b>{result}</b>
      </div>
      <Reasons heading="Why" reasons={reasons} />
      <Reasons heading="Treated as possible" reasons={cautious} />
      {checkins.length > 0 && <Heading>Check-in</Heading>}
      <Checkins checkins={checkins} />
      {onPath && (
        <Button variant="link" className="mt-2 h-auto px-0" onClick={onPath}>
          See the full path →
        </Button>
      )}
    </aside>
  );
}

function Heading({ children }: { children: ReactNode }) {
  return (
    <h2 className="text-muted-foreground mt-4 mb-1.5 text-[11px] font-bold tracking-wider uppercase">
      {children}
    </h2>
  );
}

function Reasons({ heading, reasons }: { heading: string; reasons: CaseDetail['reasons'] }) {
  if (reasons.length === 0) return null;
  return (
    <>
      <Heading>{heading}</Heading>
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
    </>
  );
}

/** The conversation as the family had it, with what the case came to beside it. */
function Conversation({
  c,
  detail,
  result,
  onPath,
}: {
  c: CaseSummary;
  detail: CaseDetail;
  result: string;
  onPath?: () => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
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
      <Summary {...detail} result={result} onPath={onPath} />
    </div>
  );
}

/** The way this case went through its chatbot's chart. */
function Path({ detail, route }: { detail: CaseDetail; route: NonNullable<CaseDetail['route']> }) {
  const chart = useProgrammeChart(detail.programme);
  const { state, outcome } = detail;
  const way = useMemo(
    () => ({ ...route, finished: state === 'finished', outcome: outcome?.id ?? null }),
    [route, state, outcome],
  );
  return <PathPane chart={chart} path={way} help={detail.questions} />;
}
