import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useSaveStudy, useStudy, type DoctorFindingsIn, type StudyView } from './api';
import { OUTCOME_NAME } from '@/features/cases/logic';

type Colour = NonNullable<DoctorFindingsIn['colour']>;
const COLOURS: Colour[] = ['pink', 'yellow', 'green'];
type HospitalOutcome = NonNullable<DoctorFindingsIn['outcome']>;
const HOSPITAL_OUTCOMES: { id: HospitalOutcome; label: string }[] = [
  { id: 'admitted', label: 'Admitted' },
  { id: 'sent_home', label: 'Treated and sent home' },
  { id: 'referred', label: 'Referred elsewhere' },
];
const HOSPITAL_OUTCOME_NAME = Object.fromEntries(HOSPITAL_OUTCOMES.map((o) => [o.id, o.label])) as Record<
  HospitalOutcome,
  string
>;
const CHOSEN: Record<Colour, string> = {
  pink: 'bg-[#c62828] text-white hover:bg-[#c62828]/90 hover:text-white',
  yellow: 'bg-[#dc8a06] text-white hover:bg-[#dc8a06]/90 hover:text-white',
  green: 'bg-[#2e7d32] text-white hover:bg-[#2e7d32]/90 hover:text-white',
};

function Entry({ caseId, v, onDone }: { caseId: string; v: StudyView; onDone: () => void }) {
  const save = useSaveStudy(caseId);
  const [colour, setColour] = useState<Colour | null>(v.doctor?.colour ?? null);
  const [findings, setFindings] = useState(v.doctor?.findings ?? '');
  const [outcome, setOutcome] = useState<HospitalOutcome | null>(v.doctor?.outcome ?? null);
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    save.mutate(
      { colour, findings, outcome },
      { onSuccess: onDone, onError: (err) => toast.error(err.message) },
    );
  };
  return (
    <form onSubmit={submit} className="mt-2 grid gap-2">
      <div role="radiogroup" aria-label="Clinician triage" className="flex flex-wrap gap-1.5">
        {COLOURS.map((c) => (
          <Button
            key={c}
            type="button"
            size="sm"
            variant="outline"
            role="radio"
            aria-checked={colour === c}
            className={cn(colour === c && CHOSEN[c])}
            onClick={() => setColour(colour === c ? null : c)}
          >
            {OUTCOME_NAME[c]}
          </Button>
        ))}
      </div>
      <div role="radiogroup" aria-label="Outcome at the hospital" className="flex flex-wrap gap-1.5">
        {HOSPITAL_OUTCOMES.map((o) => (
          <Button
            key={o.id}
            type="button"
            size="sm"
            variant="outline"
            role="radio"
            aria-checked={outcome === o.id}
            className={cn(
              outcome === o.id &&
                'bg-foreground text-background hover:bg-foreground/90 hover:text-background',
            )}
            onClick={() => setOutcome(outcome === o.id ? null : o.id)}
          >
            {o.label}
          </Button>
        ))}
      </div>
      <Textarea
        value={findings}
        onChange={(e) => setFindings(e.target.value)}
        placeholder="Clinical findings"
        aria-label="Clinical findings"
        rows={3}
      />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>
          Save
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * Clinical assessment (bots/paediatrics/src/shalamar_paediatrics/study.py): the presenting complaint, the chatbot's result, and
 * the doctor's own triage and
 * findings, entered by a doctor after seeing the child.
 */
export function StudyBar({ caseId }: { caseId: string }) {
  const view = useStudy(caseId);
  const [editing, setEditing] = useState(false);
  const v = view.data;
  if (!v) return null;
  const d = v.doctor;
  return (
    <section aria-label="Clinical assessment" className="bg-card rounded-lg border px-3 py-2 text-[13px]">
      <div className="text-muted-foreground text-[11px] font-bold tracking-wider uppercase">
        Clinical assessment
      </div>
      <dl className="mt-1 grid gap-x-3 gap-y-1 sm:grid-cols-[140px_1fr]">
        <dt className="text-muted-foreground text-xs">Presenting complaint</dt>
        <dd className="whitespace-pre-line">{v.parent_words || '—'}</dd>
        <dt className="text-muted-foreground text-xs">Chatbot triage</dt>
        <dd>{v.chatbot ? OUTCOME_NAME[v.chatbot] : 'In progress'}</dd>
        <dt className="text-muted-foreground text-xs">Clinician triage</dt>
        <dd>
          {d ? (
            <>
              {d.colour && <b>{OUTCOME_NAME[d.colour]}</b>}
              {d.outcome && <span className="block">Outcome: {HOSPITAL_OUTCOME_NAME[d.outcome]}</span>}
              {d.findings && <span className="block whitespace-pre-line">{d.findings}</span>}
              <span className="text-muted-foreground block text-xs">
                {d.by} · {when(d.at)}
              </span>
            </>
          ) : (
            'Not recorded'
          )}
        </dd>
      </dl>
      {v.can_enter &&
        (editing ? (
          <Entry caseId={caseId} v={v} onDone={() => setEditing(false)} />
        ) : (
          <Button size="sm" variant="outline" className="mt-2" onClick={() => setEditing(true)}>
            {d ? 'Edit clinician triage' : 'Record clinician triage'}
          </Button>
        ))}
    </section>
  );
}
