import { useMemo } from 'react';

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useFlowchart, useGuidelineHelp, type CaseDetail, type CaseSummary } from './api';
import { AssignmentBar } from '@/features/cases/AssignmentBar';
import { CaseHeader } from '@/features/cases/CaseHeader';
import { MedicineBar } from '@/features/cases/MedicineBar';
import { StudyBar } from '@/features/cases/StudyBar';
import { ConversationPane } from './ConversationPane';
import { MoveCase } from './MoveCase';
import { plural } from '@/features/cases/logic';
import { PathPane } from '@/features/path/PathPane';
import { routeOf } from './route';

/** A child's age: "7 mo" under two years, "3 yr" from then (as the case list shows it). */
const monthsText = (m: number | null | undefined) =>
  m == null ? '' : m < 24 ? `${String(m)} mo` : `${String(Math.floor(m / 12))} yr`;

const PILL: Record<string, string> = {
  pink: 'bg-[#c62828] text-white',
  yellow: 'bg-[#dc8a06] text-white',
  green: 'bg-[#2e7d32] text-white',
  pending: 'bg-muted text-muted-foreground',
};

export type CaseTab = 'chat' | 'path';

type Props = {
  c: CaseSummary;
  path: CaseDetail;
  family: CaseSummary[];
  tab: CaseTab;
  onTab: (t: CaseTab) => void;
  onOpen: (id: string) => void;
};

function vaccines(v: CaseDetail['immunisation']): string {
  if (v === 'not asked') return '';
  return ` · vaccines ${v === true ? 'up to date' : v === false ? 'behind' : 'not sure'}`;
}

/** One case: who and what it came to, what staff can do about it, then the conversation or the path. */
export function CaseView({ c, path, family, tab, onTab, onOpen }: Props) {
  const chart = useFlowchart();
  const help = useGuidelineHelp();
  const route = useMemo(() => routeOf(path), [path]);
  const s = path.story;

  return (
    <div className="grid gap-3">
      <CaseHeader
        c={c}
        family={family}
        onOpen={onOpen}
        canStop
        canCheckIn={path.checkins.some((k) => k.status === 'scheduled')}
        outcome={
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              PILL[path.finished ? path.outcome : 'pending'],
            )}
          >
            {path.finished ? s.headline.text : `In progress · ${plural(path.steps.length, 'answer')}`}
          </span>
        }
        about={
          <>
            <b className="text-sm">{path.patient.name}</b>
            <span className="text-muted-foreground"> ({c.case_number})</span>
            {s.age != null && `, ${monthsText(Math.round(s.age))}`}
            <span className="text-muted-foreground">
              {' · '}
              {path.on_record ? (path.patient.mr ?? 'On record') : 'Not on record'}
              {` · ${c.relation ? `${c.relation} ` : ''}${c.who} · ${when(c.started_at, '')}${vaccines(path.immunisation)}`}
              {path.finished && (
                <span title="The rulebook this outcome was decided under">
                  {' · '}
                  {path.rules_version ? `Rules ${path.rules_version}` : 'Rules: before versions were kept'}
                </span>
              )}
            </span>
          </>
        }
      >
        <MoveCase caseId={c.id} path={path} child={path.patient.name} />
      </CaseHeader>
      <AssignmentBar caseId={c.id} />
      <MedicineBar caseId={c.id} />
      <StudyBar caseId={c.id} />
      <Tabs value={tab} onValueChange={(t) => onTab(t as CaseTab)}>
        <TabsList>
          <TabsTrigger value="chat">Conversation</TabsTrigger>
          <TabsTrigger value="path">Path</TabsTrigger>
        </TabsList>
        <TabsContent value="chat">
          <ConversationPane c={c} path={path} onPath={() => onTab('path')} />
        </TabsContent>
        <TabsContent value="path">
          <PathPane chart={chart} path={route} help={help.data} unsure="Parent not sure" />
        </TabsContent>
      </Tabs>
    </div>
  );
}
