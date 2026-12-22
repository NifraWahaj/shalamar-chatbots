import { DownloadIcon } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { downloadFhir, useCheckinNow, type CaseDetail, type CaseSummary } from './api';
import { AssignmentBar } from './AssignmentBar';
import { ConversationPane } from './ConversationPane';
import { MedicineBar } from './MedicineBar';
import { MoveCase } from './MoveCase';
import { OUTCOME_NAME, monthsText, plural } from './logic';
import { PathPane } from './PathPane';
import { StopControls } from './StopControls';
import { StudyBar } from './StudyBar';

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
  const me = useCurrentUser();
  const checkinNow = useCheckinNow(c.id);
  const [choosing, setChoosing] = useState(false);
  const others = family.filter((x) => x.id !== c.id);
  const waiting = path.checkins.some((k) => k.status === 'scheduled');
  const s = path.story;

  return (
    <div className="grid gap-3">
      <div className="bg-card grid gap-2 rounded-xl border p-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={cn(
              'rounded-full px-3 py-1 text-[13px] font-semibold',
              PILL[path.finished ? path.outcome : 'pending'],
            )}
          >
            {path.finished ? s.headline.text : `In progress · ${plural(path.steps.length, 'answer')}`}
          </span>
          <span className="min-w-0 flex-1 text-[13px]">
            <b className="text-sm">{path.patient.name}</b>
            <span className="text-muted-foreground"> ({c.case_number})</span>
            {s.age != null && `, ${monthsText(Math.round(s.age))}`}
            <span className="text-muted-foreground">
              {' · '}
              {c.on_record ? (path.patient.mr ?? 'On record') : 'Not on record'}
              {` · ${c.relation ? `${c.relation} ` : ''}${c.who} · ${when(c.started_at, '')}${vaccines(path.immunisation)}`}
              {path.finished && (
                <span title="The rulebook this outcome was decided under">
                  {' · '}
                  {path.rules_version ? `Rules ${path.rules_version}` : 'Rules: before versions were kept'}
                </span>
              )}
            </span>
          </span>
          {others.length > 0 && (
            <Select value="" onValueChange={onOpen}>
              <SelectTrigger size="sm" className="w-auto" aria-label="This family's other conversations">
                <SelectValue placeholder={plural(others.length, 'other conversation')} />
              </SelectTrigger>
              <SelectContent>
                {others.map((x) => (
                  <SelectItem key={x.id} value={x.id}>
                    {x.case_number} · {x.child} · {when(x.last_at)} ·{' '}
                    {(x.state === 'abandoned'
                      ? 'left unfinished'
                      : x.state !== 'complete'
                        ? 'in progress'
                        : x.not_covered
                          ? 'not covered'
                          : (OUTCOME_NAME[x.colour ?? ''] ?? '')
                    ).toLowerCase()}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          {waiting && me.capabilities.act_on_cases && (
            <Button
              size="sm"
              variant="outline"
              title="Send the check-in now instead of waiting"
              disabled={checkinNow.isPending || checkinNow.isSuccess}
              onClick={() => checkinNow.mutate(undefined, { onError: (e) => toast.error(e.message) })}
            >
              {checkinNow.isSuccess ? 'Sending…' : 'Check in now'}
            </Button>
          )}
          {me.capabilities.export_fhir && (
            <Button
              size="sm"
              variant="ghost"
              className="text-muted-foreground h-7 px-2 text-xs"
              title="Download as a FHIR record"
              onClick={() =>
                downloadFhir(c.id, c.started_at).catch((e: unknown) => toast.error((e as Error).message))
              }
            >
              <DownloadIcon className="size-3.5" />
              Export FHIR
            </Button>
          )}
          {!c.stopped_at && <StopControls c={c} choosing={choosing} onChoosing={setChoosing} />}
        </div>
        {c.stopped_at && <StopControls c={c} choosing={choosing} onChoosing={setChoosing} />}
        <MoveCase caseId={c.id} path={path} child={path.patient.name} />
      </div>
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
          <PathPane path={path} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
