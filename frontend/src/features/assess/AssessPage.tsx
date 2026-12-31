import { CheckIcon, SearchIcon, XIcon } from 'lucide-react';
import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { LOOK } from '@/features/cases/colours';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { usePatients, useForms, useRecord, type AssessChild, type AssessForm } from './api';

type Show = 'pending' | 'recorded' | 'all';

/**
 * Clinician Assessment: the examining doctor records their own triage for each patient, without
 * seeing the chatbot's (src/shalamar/assess.py). The server never sends this page the chatbot's
 * result. Opened, it lists today's patients; a search finds any other.
 */
export function AssessPage() {
  const [typed, setTyped] = useState('');
  const [q, setQ] = useState('');
  const [show, setShow] = useState<Show>('pending');
  const [editing, setEditing] = useState<AssessChild | null>(null);
  const patients = usePatients(q);
  const forms = useForms();
  const all = patients.data?.found ?? [];
  const pending = all.filter((c) => !c.recorded);
  const recorded = all.filter((c) => c.recorded);
  const listed = q ? all : show === 'pending' ? pending : show === 'recorded' ? recorded : all;

  const search: SubmitEventHandler = (e) => {
    e.preventDefault();
    setQ(typed.trim());
  };
  const clear = () => {
    setTyped('');
    setQ('');
  };

  return (
    <>
      <PageHeader title="Clinician Assessment" />
      <div className="mx-auto grid max-w-[1100px] gap-4 p-5 text-[13px]">
        <p className="text-muted-foreground">
          Record your triage after examining the patient. The chatbot result is not shown on this page, so
          that your assessment remains independent.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <form onSubmit={search} role="search" className="relative min-w-72 flex-1">
            <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
            <Input
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder="Search by patient name, case number, MR number or phone number"
              aria-label="Search patients"
              className="bg-white pr-8 pl-8"
            />
            {typed && (
              <button
                type="button"
                onClick={clear}
                aria-label="Clear search"
                className="text-muted-foreground hover:text-foreground absolute top-1/2 right-2 -translate-y-1/2"
              >
                <XIcon className="size-4" />
              </button>
            )}
          </form>
          {!q && (
            <div role="tablist" aria-label="Show" className="bg-muted inline-flex rounded-lg p-0.5">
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
                    'rounded-md px-3 py-1.5 font-medium',
                    show === id
                      ? 'text-foreground bg-white shadow-sm'
                      : 'text-muted-foreground hover:text-foreground',
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>

        <section aria-label="Patients" className="bg-card rounded-xl border">
          <div className="flex items-baseline justify-between border-b px-4 py-2.5">
            <h2 className="text-[11px] font-bold tracking-wider uppercase">
              {q ? `Search results for “${q}”` : 'Today’s patients'}
            </h2>
            {q && (
              <Button variant="link" size="sm" className="h-auto px-0" onClick={clear}>
                Back to today’s patients
              </Button>
            )}
          </div>
          {patients.isError ? (
            <p role="alert" className="text-destructive p-4">
              {patients.error.message}
            </p>
          ) : patients.isPending ? (
            <p className="text-muted-foreground p-4">Loading…</p>
          ) : listed.length === 0 ? (
            <p className="text-muted-foreground p-6 text-center">{empty(q, show)}</p>
          ) : (
            <Table label="Patient list" aria-label="Patients">
              <TableHeader>
                <TableRow>
                  <TableHead>Patient</TableHead>
                  <TableHead>Case</TableHead>
                  <TableHead>Contact</TableHead>
                  <TableHead>Check started</TableHead>
                  <TableHead>Assessment</TableHead>
                  <TableHead className="text-right">
                    <span className="sr-only">Action</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {listed.map((c) => (
                  <Row key={c.case_number} c={c} onOpen={() => setEditing(c)} />
                ))}
              </TableBody>
            </Table>
          )}
        </section>
      </div>
      <AssessmentDialog
        c={editing}
        form={forms.data?.find((f) => f.programme === editing?.programme)}
        onClose={() => setEditing(null)}
      />
    </>
  );
}

function empty(q: string, show: Show): string {
  if (q) return 'No patients match this search. Check the spelling, or search by phone number.';
  if (show === 'pending') return 'All of today’s patients have an assessment recorded.';
  if (show === 'recorded') return 'No assessments have been recorded today.';
  return 'No patients have started a check today.';
}

function Row({ c, onOpen }: { c: AssessChild; onOpen: () => void }) {
  const r = c.recorded;
  return (
    <TableRow>
      <TableCell>
        <b className="block">{c.patient || 'Name not recorded'}</b>
        <span className="text-muted-foreground text-xs">{c.age}</span>
      </TableCell>
      <TableCell>
        <span className="font-mono text-xs">{c.case_number}</span>
        <span className="text-muted-foreground block text-xs">{c.programme_name}</span>
      </TableCell>
      <TableCell className="text-muted-foreground">
        {[c.relation, c.who].filter(Boolean).join(' ') || '—'}
      </TableCell>
      <TableCell className="text-muted-foreground">{c.started_at ? when(c.started_at) : '—'}</TableCell>
      <TableCell>
        {r ? (
          <>
            <Badge className="bg-success-bg text-success">
              <CheckIcon /> Recorded
            </Badge>
            <span className="text-muted-foreground block text-xs">
              {r.mine ? 'By you' : r.by} · {when(r.at)}
            </span>
          </>
        ) : (
          <Badge variant="outline">Pending</Badge>
        )}
      </TableCell>
      <TableCell className="text-right">
        {!r ? (
          <Button size="sm" onClick={onOpen}>
            Record assessment
          </Button>
        ) : r.mine ? (
          <Button size="sm" variant="outline" onClick={onOpen}>
            Edit
          </Button>
        ) : null}
      </TableCell>
    </TableRow>
  );
}

function AssessmentDialog({
  c,
  form,
  onClose,
}: {
  c: AssessChild | null;
  form: AssessForm | undefined;
  onClose: () => void;
}) {
  return (
    <Dialog open={c !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        {c && form && <AssessmentForm key={c.case_number} c={c} form={form} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}

function AssessmentForm({ c, form, onClose }: { c: AssessChild; form: AssessForm; onClose: () => void }) {
  const save = useRecord(c.case_number);
  const before = c.recorded?.mine ? c.recorded : null;
  const [outcome, setOutcome] = useState<string | null>(before?.outcome ?? null);
  const [hospital, setHospital] = useState<string | null>(before?.hospital ?? null);
  const [findings, setFindings] = useState(before?.findings ?? '');
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!outcome) return;
    save.mutate(
      { outcome, findings, hospital },
      {
        onSuccess: () => {
          toast.success(`Assessment ${before ? 'updated' : 'recorded'} for ${c.patient || c.case_number}.`);
          onClose();
        },
        onError: (err) => toast.error(err.message),
      },
    );
  };
  return (
    <form onSubmit={submit} className="grid gap-4 text-[13px]">
      <DialogHeader>
        <DialogTitle>{before ? 'Edit assessment' : 'Record assessment'}</DialogTitle>
        <DialogDescription>{[c.patient, c.age, c.case_number].filter(Boolean).join(' · ')}</DialogDescription>
      </DialogHeader>
      <fieldset className="grid gap-1.5">
        <legend className="mb-1.5 font-medium">Clinician triage</legend>
        <div role="group" aria-label="Clinician triage" className="flex flex-wrap gap-1.5">
          {form.outcomes.map((o) => (
            <Button
              key={o.id}
              type="button"
              size="sm"
              variant="outline"
              aria-pressed={outcome === o.id}
              className={cn(outcome === o.id && LOOK[o.colour].chosen)}
              onClick={() => setOutcome(o.id)}
            >
              {o.label}
            </Button>
          ))}
        </div>
      </fieldset>
      {form.hospital.length > 0 && (
        <fieldset className="grid gap-1.5">
          <legend className="mb-1.5 font-medium">
            Outcome at the hospital <span className="text-muted-foreground font-normal">(if known)</span>
          </legend>
          <div role="group" aria-label="Outcome at the hospital" className="flex flex-wrap gap-1.5">
            {form.hospital.map((h) => (
              <Button
                key={h.id}
                type="button"
                size="sm"
                variant="outline"
                aria-pressed={hospital === h.id}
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
        </fieldset>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="findings">Clinical findings</Label>
        <Textarea
          id="findings"
          value={findings}
          onChange={(e) => setFindings(e.target.value)}
          rows={4}
          className="bg-white"
        />
        <span className="text-muted-foreground text-xs">Do not include patient names.</span>
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" disabled={!outcome || save.isPending}>
          Save assessment
        </Button>
      </DialogFooter>
    </form>
  );
}
