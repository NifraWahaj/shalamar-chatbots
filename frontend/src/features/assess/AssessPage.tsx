import { CheckIcon } from 'lucide-react';
import { useState, type ReactNode, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { LOOK } from '@/features/cases/colours';
import { when } from '@/lib/format';
import { useDebounced } from '@/lib/use-debounced';
import { cn } from '@/lib/utils';

import { usePatients, useForms, useRecord, type AssessChild, type AssessForm } from './api';

type Show = 'pending' | 'recorded' | 'all';
type Draft = { outcome: string | null; hospital: string | null; findings: string };
const card = 'bg-card min-w-0 rounded-xl border p-5';

/**
 * Clinician Assessment: the examining doctor records their own triage for each patient, without
 * seeing the chatbot's (src/shalamar/assess.py). The server never sends this page the chatbot's
 * result. Today's patients are listed on the left; a search finds any other. The chosen patient, and
 * the doctor's own assessment of them, are on the right.
 */
export function AssessPage() {
  const [typed, setTyped] = useState('');
  const asked = useDebounced(typed.trim());
  const q = asked.length < 2 ? '' : asked;
  const [show, setShow] = useState<Show>('pending');
  const [picked, setPicked] = useState<string | null>(null);
  // Kept while other patients are looked at, until saved.
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const patients = usePatients(q);
  const forms = useForms();
  const all = patients.data?.found ?? [];
  const pending = all.filter((c) => !c.recorded);
  const recorded = all.filter((c) => c.recorded);
  const listed = q ? all : show === 'pending' ? pending : show === 'recorded' ? recorded : all;
  const [kept, setKept] = useState<AssessChild | null>(null);
  // The chosen patient stays open when a save moves them out of the list shown.
  const c = all.find((f) => f.case_number === picked) ?? (kept?.case_number === picked ? kept : null);

  const pick = (f: AssessChild) => {
    setPicked(f.case_number);
    setKept(f);
  };
  const back = () => {
    setPicked(null);
    document.getElementById('find-patient')?.focus();
  };

  return (
    <div className="grid text-[13px] md:min-h-[calc(100vh-56px)] md:grid-cols-[340px_minmax(0,1fr)]">
      <PageHeader title="Clinician Assessment" />
      <aside
        aria-label="Patients"
        className={cn(
          'bg-card border-r md:sticky md:top-0 md:block md:max-h-[calc(100vh-56px)] md:overflow-y-auto',
          c && 'hidden',
        )}
      >
        <div role="search" className="grid gap-2 border-b p-4">
          <Label htmlFor="find-patient">Find a patient</Label>
          <Input
            id="find-patient"
            type="search"
            autoComplete="off"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="Name, case number, MR number or phone"
            aria-label="Search patients"
          />
          {q ? (
            <p role="status" className="text-muted-foreground text-xs">
              {patients.data && `${all.length} found for “${q}”`}
            </p>
          ) : (
            <>
              <p role="status" className="text-muted-foreground text-xs">
                {patients.data && `Today’s patients: ${recorded.length} of ${all.length} assessed`}
              </p>
              <div role="tablist" aria-label="Show" className="bg-muted grid grid-cols-3 rounded-lg p-0.5">
                {(
                  [
                    ['pending', `Pending (${pending.length})`],
                    ['recorded', `Recorded (${recorded.length})`],
                    ['all', `All (${all.length})`],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    role="tab"
                    aria-selected={show === id}
                    onClick={() => setShow(id)}
                    className={cn(
                      'rounded-md px-2 py-1 text-xs font-medium',
                      show === id
                        ? 'text-foreground bg-white shadow-sm'
                        : 'text-muted-foreground hover:text-foreground',
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
        {patients.isError ? (
          <p role="alert" className="text-destructive p-4">
            {patients.error.message}
          </p>
        ) : patients.isPending ? (
          <p className="text-muted-foreground p-4">Loading…</p>
        ) : listed.length === 0 ? (
          <p className="text-muted-foreground p-4">{empty(q, show)}</p>
        ) : (
          <ul aria-label="Patient list">
            {listed.map((f) => (
              <li key={f.case_number}>
                <button
                  type="button"
                  aria-current={f.case_number === c?.case_number}
                  onClick={() => pick(f)}
                  className="hover:bg-muted aria-[current=true]:bg-success-bg flex w-full items-center justify-between gap-2 border-b px-4 py-3 text-left"
                >
                  <span className="min-w-0">
                    <b className="block text-sm">{f.patient || 'Name not recorded'}</b>
                    <span className="text-muted-foreground text-xs">
                      {[f.case_number, f.age, f.started_at && when(f.started_at)].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                  {f.recorded ? (
                    <Badge className="bg-success-bg text-success">
                      <CheckIcon /> Recorded
                    </Badge>
                  ) : (
                    <Badge variant="outline">Pending</Badge>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>
      <section aria-label="Patient" className={cn('min-w-0 p-4 md:block md:p-5', !c && 'hidden')}>
        {c ? (
          <Patient
            key={c.case_number}
            c={c}
            form={forms.data?.find((f) => f.programme === c.programme)}
            draft={drafts[c.case_number]}
            onDraft={(d) => setDrafts((was) => ({ ...was, [c.case_number]: d }))}
            onSaved={() =>
              setDrafts((was) => {
                const { [c.case_number]: _, ...rest } = was;
                return rest;
              })
            }
            onBack={back}
          />
        ) : (
          <div className={cn(card, 'mx-auto max-w-2xl')}>
            <h2 className="text-lg font-semibold">Who is here now?</h2>
            <p className="text-muted-foreground mt-1">
              Examine the patient first, then choose them from the list or find them by name, case number, MR
              number or phone number. The chatbot result is not shown on this page, so that your assessment
              remains independent.
            </p>
          </div>
        )}
      </section>
    </div>
  );
}

function empty(q: string, show: Show): string {
  if (q) return 'No patients match this search. Check the spelling, or search by phone number.';
  if (show === 'pending') return 'All of today’s patients have an assessment recorded.';
  if (show === 'recorded') return 'No assessments have been recorded today.';
  return 'No patients have started a check today. Search to find a patient from another day.';
}

function Patient({
  c,
  form,
  draft,
  onDraft,
  onSaved,
  onBack,
}: {
  c: AssessChild;
  form: AssessForm | undefined;
  draft: Draft | undefined;
  onDraft: (d: Draft) => void;
  onSaved: () => void;
  onBack: () => void;
}) {
  const r = c.recorded;
  const [editing, setEditing] = useState(false);
  return (
    <div className="mx-auto grid max-w-[760px] gap-4">
      <div className={card}>
        <Button variant="link" size="sm" className="mb-2 h-auto px-0 md:hidden" onClick={onBack}>
          Back to patients
        </Button>
        <h2 className="mb-3 text-xl font-semibold">{c.patient || 'Name not recorded'}</h2>
        <Facts
          rows={[
            ['Age', c.age ?? 'Not recorded'],
            ['Case', `${c.case_number} · ${c.programme_name}`],
            ['Contact', [c.relation, c.who].filter(Boolean).join(' ') || '—'],
            ['Check started', c.started_at ? when(c.started_at) : '—'],
          ]}
        />
      </div>
      {!form ? (
        <div className={card}>
          <p className="text-muted-foreground">Loading…</p>
        </div>
      ) : r && !r.mine ? (
        <div className={card}>
          <p role="status" className="text-success font-semibold">
            Assessment recorded by {r.by} · {when(r.at)}
          </p>
          <p className="text-muted-foreground mt-1">Only they can edit it.</p>
        </div>
      ) : r && !editing ? (
        <div className={card}>
          <p role="status" className="text-success mb-3 font-semibold">
            Your assessment · {when(r.at)}
          </p>
          <Facts
            rows={[
              ['Clinician triage', form.outcomes.find((o) => o.id === r.outcome)?.label ?? r.outcome ?? '—'],
              ...(form.hospital.length > 0
                ? [
                    [
                      'At the hospital',
                      form.hospital.find((h) => h.id === r.hospital)?.label ?? 'Not known yet',
                    ] as [string, ReactNode],
                  ]
                : []),
              ['Clinical findings', r.findings || '—'],
            ]}
          />
          <div className="mt-4 flex justify-end">
            <Button variant="outline" onClick={() => setEditing(true)}>
              Edit
            </Button>
          </div>
        </div>
      ) : (
        <AssessmentForm
          c={c}
          form={form}
          draft={
            draft ?? {
              outcome: r?.outcome ?? null,
              hospital: r?.hospital ?? null,
              findings: r?.findings ?? '',
            }
          }
          onDraft={onDraft}
          onDone={() => {
            onSaved();
            setEditing(false);
          }}
          onCancel={r ? () => setEditing(false) : undefined}
        />
      )}
    </div>
  );
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[130px_minmax(0,1fr)] gap-x-3 gap-y-1.5">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="font-semibold break-words whitespace-pre-wrap">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function AssessmentForm({
  c,
  form,
  draft,
  onDraft,
  onDone,
  onCancel,
}: {
  c: AssessChild;
  form: AssessForm;
  draft: Draft;
  onDraft: (d: Draft) => void;
  onDone: () => void;
  onCancel?: () => void;
}) {
  const save = useRecord(c.case_number);
  const [missing, setMissing] = useState('');
  const editing = Boolean(c.recorded);
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    const { outcome, hospital, findings } = draft;
    setMissing(outcome ? '' : 'Choose the clinician triage first.');
    if (!outcome) return;
    save.mutate(
      { outcome, findings, hospital },
      {
        onSuccess: () => {
          toast.success(`Assessment ${editing ? 'updated' : 'recorded'} for ${c.patient || c.case_number}.`);
          onDone();
        },
        onError: (err) => toast.error(err.message),
      },
    );
  };
  const problem = missing || save.error?.message;
  return (
    <form onSubmit={submit} noValidate aria-label="Assessment" className={cn(card, 'grid gap-4')}>
      <h3 className="text-base font-semibold">{editing ? 'Edit assessment' : 'Record assessment'}</h3>
      <fieldset>
        <legend className="mb-1.5 font-medium">Clinician triage</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {form.outcomes.map((o) => (
            <label
              key={o.id}
              className={cn(
                'flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border px-3 font-semibold',
                draft.outcome === o.id && cn('border-current', LOOK[o.colour].tag),
              )}
            >
              <input
                type="radio"
                name="triage"
                className="size-4 accent-current"
                checked={draft.outcome === o.id}
                onChange={() => onDraft({ ...draft, outcome: o.id })}
              />
              {o.label}
            </label>
          ))}
        </div>
      </fieldset>
      {form.hospital.length > 0 && (
        <fieldset>
          <legend className="mb-1.5 font-medium">
            Outcome at the hospital <span className="text-muted-foreground font-normal">(if known)</span>
          </legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {form.hospital.map((h) => (
              <label
                key={h.id}
                className={cn(
                  'flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border px-3 font-semibold',
                  draft.hospital === h.id && 'border-foreground bg-muted',
                )}
              >
                <input
                  type="checkbox"
                  className="size-4 accent-current"
                  checked={draft.hospital === h.id}
                  onChange={() => onDraft({ ...draft, hospital: draft.hospital === h.id ? null : h.id })}
                />
                {h.label}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="findings">Clinical findings</Label>
        <Textarea
          id="findings"
          rows={5}
          maxLength={4000}
          className="bg-white"
          placeholder="What you see and find in the patient"
          value={draft.findings}
          onChange={(e) => onDraft({ ...draft, findings: e.target.value })}
        />
        <span className="text-muted-foreground text-xs">Do not include patient names or phone numbers.</span>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-3">
        {problem && (
          <p role="alert" className="text-destructive flex-1 font-medium">
            {problem}
          </p>
        )}
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button type="submit" disabled={save.isPending}>
          Save assessment
        </Button>
      </div>
      <p className="text-muted-foreground text-right text-xs">
        You can edit your own assessment later. Every change is kept in the Audit Log.
      </p>
    </form>
  );
}
