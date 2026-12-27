import { useState, type ReactNode, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { when } from '@/lib/format';

import { useMedicine, useStartMedicine, useStopMedicine, type CourseIn, type MedicineView } from './api';

type Course = MedicineView['courses'][number];
const REMIND: Record<CourseIn['reminder'], string> = {
  dose: 'At each dose',
  daily: 'Daily check',
  both: 'Both',
};
const FOOD_NONE = '__none__';

const dayMonth = (iso: string) => {
  const d = new Date(`${iso}T00:00:00`);
  return `${String(d.getDate())} ${d.toLocaleString('en-GB', { month: 'short' })}`;
};

function courseStatus(c: Course): string {
  if (c.status === 'active') return `Active, ${dayMonth(c.start_date)} to ${dayMonth(c.end_date)}`;
  if (c.status === 'finished') return `Finished ${dayMonth(c.end_date)}`;
  return `Stopped by ${c.stopped_by}${c.stopped_at ? ` · ${when(c.stopped_at)}` : ''}`;
}

function CourseRow({
  c,
  told,
  canStop,
  onStop,
}: {
  c: Course;
  told: string;
  canStop: boolean;
  onStop: () => void;
}) {
  const doses = c.reminder !== 'daily' ? `Doses: ${String(c.given)} given, ${String(c.missed)} missed` : '';
  const daily =
    c.reminder !== 'dose'
      ? `Daily checks: ${String(c.daily_all)} all given, ${String(c.daily_some)} missed some, ${String(c.daily_stopped)} stopped`
      : '';
  return (
    <div className="border-t py-2 first:border-t-0">
      <b>{c.text}</b>
      <p className="text-muted-foreground text-xs">
        {courseStatus(c)} · {c.days} days · {c.times.join(', ')} · reminders: {REMIND[c.reminder]} ·
        prescribed by {c.prescribed_by}
        {c.entered_by !== c.prescribed_by && `, entered by ${c.entered_by}`}
      </p>
      <p className="text-muted-foreground text-xs">{[doses, daily].filter(Boolean).join(' · ')}</p>
      {c.reaction > 0 && (
        <p className="bg-danger-bg text-destructive mt-1 rounded px-2 py-1 text-xs font-semibold">
          Reaction reported by the family: {told}. Reminders stopped.
        </p>
      )}
      {canStop && c.status === 'active' && (
        <Button size="sm" variant="outline" className="mt-1 h-7" onClick={onStop}>
          Stop reminders
        </Button>
      )}
    </div>
  );
}

function CourseForm({ v, caseId, onDone }: { v: MedicineView; caseId: string; onDone: () => void }) {
  const start = useStartMedicine(caseId);
  const confirm = useConfirm();
  const usual = Math.min(3, v.max_per_day);
  const [f, setF] = useState<CourseIn>({
    medicine: '',
    strength: '',
    dose: '',
    per_day: usual,
    times: v.default_times[String(usual)] ?? [],
    food: '',
    days: Math.min(5, v.max_days),
    start_date: v.today,
    reminder: 'both',
    prescribed_by: v.prescriber,
  });
  const set = <K extends keyof CourseIn>(k: K, value: CourseIn[K]) => setF((x) => ({ ...x, [k]: value }));

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void (async () => {
      const ok = await confirm({
        title: `Start reminders for ${f.medicine || 'this medicine'}?`,
        description: 'The family is told the medicine and its precautions now.',
        confirmLabel: 'Start follow-up',
      });
      if (ok) start.mutate(f, { onSuccess: onDone, onError: (err) => toast.error(err.message) });
    })();
  };

  const field = (id: string, label: string, input: ReactNode) => (
    <div className="grid gap-1">
      <Label htmlFor={id} className="text-xs">
        {label}
      </Label>
      {input}
    </div>
  );
  return (
    <form onSubmit={submit} className="mt-2 grid grid-cols-2 gap-2 rounded-lg border p-3 md:grid-cols-3">
      {field(
        'm-med',
        'Medicine',
        <Input
          id="m-med"
          value={f.medicine}
          onChange={(e) => set('medicine', e.target.value)}
          placeholder="Amoxicillin syrup"
        />,
      )}
      {field(
        'm-str',
        'Strength',
        <Input
          id="m-str"
          value={f.strength}
          onChange={(e) => set('strength', e.target.value)}
          placeholder="250 mg / 5 ml"
        />,
      )}
      {field(
        'm-dose',
        'Dose',
        <Input id="m-dose" value={f.dose} onChange={(e) => set('dose', e.target.value)} placeholder="5 ml" />,
      )}
      <fieldset className="grid gap-1">
        <legend className="mb-1 text-xs font-medium">Times a day</legend>
        <Input
          type="number"
          min={1}
          max={v.max_per_day}
          value={f.per_day}
          aria-label="Times a day"
          className="w-20"
          onChange={(e) => {
            const n = Math.min(v.max_per_day, Math.max(1, Number(e.target.value) || 1));
            setF((x) => ({ ...x, per_day: n, times: v.default_times[String(n)] ?? [] }));
          }}
        />
      </fieldset>
      <fieldset className="grid gap-1">
        <legend className="mb-1 text-xs font-medium">Dose times</legend>
        {f.times.map((t, i) => (
          <label key={i} className="flex items-center gap-2 text-xs">
            <span className="w-12 shrink-0">Dose {i + 1}</span>
            <Input
              type="time"
              value={t}
              aria-label={`Dose ${String(i + 1)} time`}
              onChange={(e) =>
                set(
                  'times',
                  f.times.map((x, j) => (j === i ? e.target.value : x)),
                )
              }
            />
          </label>
        ))}
      </fieldset>
      {field(
        'm-food',
        'Food',
        <Select
          value={f.food || FOOD_NONE}
          onValueChange={(x) => set('food', x === FOOD_NONE ? '' : (x as CourseIn['food']))}
        >
          <SelectTrigger id="m-food" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={FOOD_NONE}>Not stated</SelectItem>
            <SelectItem value="before">Before food</SelectItem>
            <SelectItem value="after">After food</SelectItem>
          </SelectContent>
        </Select>,
      )}
      {field(
        'm-days',
        'Days',
        <Input
          id="m-days"
          type="number"
          min={1}
          max={v.max_days}
          value={f.days}
          onChange={(e) => set('days', Number(e.target.value))}
        />,
      )}
      {field(
        'm-start',
        'From',
        <Input
          id="m-start"
          type="date"
          value={f.start_date}
          onChange={(e) => set('start_date', e.target.value)}
        />,
      )}
      {field(
        'm-rem',
        'Reminders',
        <Select value={f.reminder} onValueChange={(x) => set('reminder', x as CourseIn['reminder'])}>
          <SelectTrigger id="m-rem" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(REMIND).map(([k, l]) => (
              <SelectItem key={k} value={k}>
                {l}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>,
      )}
      {field(
        'm-by',
        'Prescribed by',
        <Input id="m-by" value={f.prescribed_by} onChange={(e) => set('prescribed_by', e.target.value)} />,
      )}
      <div className="col-span-full flex gap-2">
        <Button type="submit" size="sm" disabled={start.isPending}>
          Start follow-up
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * Medicine follow-up, for any chatbot that declares its reminders (src/shalamar/medicine.py): a doctor
 * (Medical Officer or PG Trainee and above) adds the medicine they prescribed; the family is reminded at each dose, once a day, or
 * both. Everyone sees what the family answered.
 */
export function MedicineBar({ caseId }: { caseId: string }) {
  const view = useMedicine(caseId);
  const stop = useStopMedicine(caseId);
  const confirm = useConfirm();
  const [adding, setAdding] = useState(false);
  const v = view.data;
  if (!v || (!v.courses.length && !v.can_prescribe)) return null;
  return (
    <section aria-label="Medicine follow-up" className="bg-card rounded-lg border px-3 py-2 text-[13px]">
      <div className="flex items-baseline gap-3">
        <span className="text-muted-foreground text-[11px] font-bold tracking-wider uppercase">
          Medicine follow-up
        </span>
        {!v.courses.length && <span className="text-muted-foreground text-xs">None yet</span>}
      </div>
      {v.courses.map((c) => (
        <CourseRow
          key={c.id}
          c={c}
          told={v.reaction_told}
          canStop={v.can_prescribe}
          onStop={() =>
            void confirm({
              title: 'Stop the reminders for this medicine?',
              description: 'The family is told the doctor has stopped them.',
              confirmLabel: 'Stop reminders',
              destructive: true,
            }).then((ok) => ok && stop.mutate(c.id, { onError: (e) => toast.error(e.message) }))
          }
        />
      ))}
      {v.can_prescribe &&
        (adding ? (
          <CourseForm v={v} caseId={caseId} onDone={() => setAdding(false)} />
        ) : (
          <Button size="sm" variant="outline" className="mt-1" onClick={() => setAdding(true)}>
            Add medicine
          </Button>
        ))}
    </section>
  );
}
