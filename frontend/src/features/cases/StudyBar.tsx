import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useSaveStudy, useStudy, type StudyView } from './api';
import { LOOK } from './colours';

function Entry({ caseId, v, onDone }: { caseId: string; v: StudyView; onDone: () => void }) {
  const save = useSaveStudy(caseId);
  const [outcome, setOutcome] = useState(v.doctor?.outcome?.id ?? null);
  const [findings, setFindings] = useState(v.doctor?.findings ?? '');
  const [hospital, setHospital] = useState(v.doctor?.hospital?.id ?? null);
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    save.mutate(
      { outcome, findings, hospital },
      { onSuccess: onDone, onError: (err) => toast.error(err.message) },
    );
  };
  return (
    <form onSubmit={submit} className="mt-2 grid gap-2">
      <div role="radiogroup" aria-label="Clinician triage" className="flex flex-wrap gap-1.5">
        {v.outcomes.map((o) => (
          <Button
            key={o.id}
            type="button"
            size="sm"
            variant="outline"
            role="radio"
            aria-checked={outcome === o.id}
            className={cn(outcome === o.id && LOOK[o.colour].chosen)}
            onClick={() => setOutcome(outcome === o.id ? null : o.id)}
          >
            {o.label}
          </Button>
        ))}
      </div>
      {v.hospital.length > 0 && (
        <div role="radiogroup" aria-label="Outcome at the hospital" className="flex flex-wrap gap-1.5">
          {v.hospital.map((h) => (
            <Button
              key={h.id}
              type="button"
              size="sm"
              variant="outline"
              role="radio"
              aria-checked={hospital === h.id}
              className={cn(
                hospital === h.id &&
                  'bg-foreground text-background hover:bg-foreground/90 hover:text-background',
              )}
              onClick={() => setHospital(hospital === h.id ? null : h.id)}
            >
              {h.label}
            </Button>
          ))}
        </div>
      )}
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
 * Clinical assessment, for any chatbot with a study (src/shalamar/study.py): the presenting complaint
 * if its chatbot gives it, the chatbot's result, and the doctor's own triage and findings, entered by
 * a doctor after seeing the patient.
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
        {v.opening != null && (
          <>
            <dt className="text-muted-foreground text-xs">Presenting complaint</dt>
            <dd className="whitespace-pre-line">{v.opening || '—'}</dd>
          </>
        )}
        <dt className="text-muted-foreground text-xs">Chatbot triage</dt>
        <dd>{v.chatbot?.label ?? 'In progress'}</dd>
        <dt className="text-muted-foreground text-xs">Clinician triage</dt>
        <dd>
          {d ? (
            <>
              {d.outcome && <b>{d.outcome.label}</b>}
              {d.hospital && <span className="block">Outcome: {d.hospital.label}</span>}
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
