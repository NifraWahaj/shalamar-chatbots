import { XIcon } from 'lucide-react';
import { useRef, useState, type SubmitEventHandler } from 'react';

import { useConfirm } from '@/components/confirm-context';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

import { openNumber, useRegisterPerson, type RegisterForm as Form } from './api';
import { AskFirst } from './AskFirst';
import { issuedCode, type IssuedCodes } from './codes';
import { blank, capital, RELATIONS, wholeNumber, type Relation } from './logic';
import { PersonFields } from './PersonFields';
import { ChoiceSelect } from './ChoiceSelect';
import type { Checked } from './sections';

type Person = { key: number; values: Record<string, string>; saved: boolean };
type Part = { agreed: boolean; study: boolean; people: Person[]; error: string | null };
/** What is known of the number typed: already this staff member's to open, or another chatbot's. */
type Known = 'new' | 'ours' | 'elsewhere';

type Props = {
  forms: Form[];
  onClose: () => void;
  onCodes: (codes: IssuedCodes) => void;
  onOpenNumber: (phone: string) => void;
  checked: Checked;
};

/**
 * Register a family: the number, the chatbots it is for, and each one's own details and "agreed"
 * tick. Each chatbot saves on its own, so one that fails never loses what another has saved.
 */
export function RegisterForm({ forms, onClose, onCodes, onOpenNumber, checked }: Props) {
  const register = useRegisterPerson();
  const confirm = useConfirm();
  const keys = useRef(0);
  const person = (f: Form): Person => ({ key: ++keys.current, values: blank(f.fields), saved: false });

  const [phone, setPhone] = useState('');
  const [relation, setRelation] = useState<Relation>('Mother');
  const [known, setKnown] = useState<Known>('new');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [parts, setParts] = useState<Record<string, Part>>(() =>
    forms.length === 1 && forms[0]
      ? { [forms[0].programme]: { agreed: false, study: false, people: [person(forms[0])], error: null } }
      : {},
  );

  const chosen = forms.flatMap((form) => {
    const part = parts[form.programme];
    return part ? [{ form, part }] : [];
  });
  const saved = Object.values(parts).some((p) => p.people.some((x) => x.saved));
  const setPart = (id: string, patch: Partial<Part>) =>
    setParts((all) => (all[id] ? { ...all, [id]: { ...all[id], ...patch } } : all));

  const pick = (f: Form, on: boolean) =>
    setParts(({ [f.programme]: was, ...rest }) =>
      on
        ? { ...rest, [f.programme]: was ?? { agreed: false, study: false, people: [person(f)], error: null } }
        : rest,
    );

  /** Looked up when the number is typed in full, so staff are told before filling in the rest. */
  const look = async (): Promise<Known> => {
    if (saved || !wholeNumber(phone)) return known;
    try {
      const n = await openNumber(phone);
      const now = n.programmes.some((p) => p.on) ? 'ours' : n.elsewhere ? 'elsewhere' : 'new';
      setKnown(now);
      return now;
    } catch {
      return known; // the server checks again when it is saved
    }
  };

  const save = async () => {
    setError(null);
    setBusy(true);
    const codes: IssuedCodes['codes'] = [];
    const warnings: string[] = [];
    let hours = 24;
    let failed = false;
    const before = await look();
    if (before === 'ours') {
      setBusy(false);
      return;
    }
    let existing = saved || before === 'elsewhere';
    for (const { form: f, part } of chosen) {
      const people = [...part.people];
      let problem: string | null = null;
      for (const [i, p] of people.entries()) {
        if (p.saved) continue;
        try {
          const out = await checked((confirm_duplicate) =>
            register.mutateAsync({
              phone,
              relation,
              programme: f.programme,
              values: p.values,
              agreed: part.agreed,
              study: part.study,
              to_existing: existing,
              confirm_duplicate,
            }),
          );
          existing = true;
          people[i] = { ...p, saved: true };
          codes.push(issuedCode(f, out, p.values['name'] ?? '', relation));
          warnings.push(...out.warnings);
          hours = out.code_hours;
        } catch (e) {
          problem = (e as Error).message;
          failed = true;
          break;
        }
      }
      setPart(f.programme, { people, error: problem });
    }
    setBusy(false);
    // The codes are shown once, so whatever was saved is shown now even when something else failed.
    if (codes.length)
      onCodes({ title: failed ? 'Codes so far' : 'Family registered', codes, hours, warnings });
    if (!failed) onClose();
  };

  const filled =
    !saved &&
    (phone.trim() !== '' ||
      Object.values(parts).some(
        (p) => p.agreed || p.people.some((x) => Object.values(x.values).some((v) => v !== '')),
      ));
  const unfinished = saved && Object.values(parts).some((p) => p.error);
  // Closing (Escape, the X) never loses a half-filled form without asking.
  const close = async () => {
    if (filled || unfinished) {
      const ok = await confirm({
        title: unfinished ? 'Close without registering the rest?' : 'Discard this family?',
        description: unfinished
          ? 'Saved registrations are kept. Unsaved details are lost.'
          : 'Unsaved details are lost, and the family is not registered.',
        confirmLabel: unfinished ? 'Close' : 'Discard',
        cancelLabel: 'Keep editing',
        destructive: true,
      });
      if (!ok) return;
    }
    onClose();
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!wholeNumber(phone)) setError('Enter the mobile number in full, for example 0300 1234567.');
    else void save();
  };

  const ready = chosen.length > 0 && chosen.every(({ part }) => part.agreed) && known !== 'ours';
  return (
    <Dialog open onOpenChange={(open) => !open && void close()}>
      {/* Not closed by a click outside: closing a popup in front of it (the codes, a question) is one. */}
      <DialogContent
        className="max-h-[90vh] overflow-y-auto sm:max-w-[560px]"
        onInteractOutside={(e) => e.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Register a family</DialogTitle>
          <DialogDescription>One number per family.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} autoComplete="off" className="grid gap-3">
          <fieldset>
            <legend className="text-sm font-medium">Mobile number</legend>
            <div className="mt-1.5 grid grid-cols-[1fr_120px] gap-1.5">
              <Input
                value={phone}
                onChange={(e) => {
                  setPhone(e.target.value);
                  setKnown('new');
                }}
                onBlur={() => void look()}
                placeholder="0300 1234567"
                inputMode="tel"
                aria-label="Mobile number"
                disabled={saved}
              />
              <ChoiceSelect
                value={relation}
                options={RELATIONS}
                onChange={(r) => setRelation(r as Relation)}
                label="Who the number belongs to"
                disabled={saved}
              />
            </div>
            <div role="status" className="text-[13px] text-amber-800 empty:hidden">
              {known === 'ours' && (
                <p className="mt-1.5 flex flex-wrap items-center gap-2">
                  This number is already registered.
                  <Button type="button" size="sm" variant="outline" onClick={() => onOpenNumber(phone)}>
                    Open it
                  </Button>
                </p>
              )}
              {known === 'elsewhere' && (
                <p className="mt-1.5">
                  This number already uses another Shalamar chatbot. Confirm the number before continuing.
                </p>
              )}
            </div>
          </fieldset>

          {forms.length > 1 && (
            <fieldset>
              <legend className="text-sm font-medium">Chatbots</legend>
              <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1.5 text-sm">
                {forms.map((f) => (
                  <label key={f.programme} className="flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={Boolean(parts[f.programme])}
                      disabled={parts[f.programme]?.people.some((p) => p.saved)}
                      onChange={(e) => pick(f, e.target.checked)}
                    />
                    {f.name}
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          {chosen.map(({ form: f, part }) => (
            <PartForm
              key={f.programme}
              form={f}
              part={part}
              titled={forms.length > 1}
              onChange={(patch) => setPart(f.programme, patch)}
              another={() => person(f)}
            />
          ))}

          <Button type="submit" className="w-full" disabled={busy || !ready}>
            {saved ? 'Retry unsaved registrations' : 'Register and issue code'}
          </Button>
          <div role="alert" className="text-destructive text-[13px] empty:hidden">
            {error}
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** One chatbot's part of the form: what to read out and tick, then who it is for. */
function PartForm({
  form: f,
  part,
  titled,
  onChange,
  another,
}: {
  form: Form;
  part: Part;
  titled: boolean;
  onChange: (patch: Partial<Part>) => void;
  another: () => Person;
}) {
  const one = capital(f.one);
  return (
    <section aria-label={f.name} className={titled ? 'grid gap-2 border-t pt-3' : 'grid gap-2'}>
      {titled && <h3 className="text-sm font-bold">{f.name}</h3>}
      <AskFirst
        form={f}
        agreed={part.agreed}
        onChange={(agreed) => onChange({ agreed })}
        study={part.study}
        onStudy={(study) => onChange({ study })}
        disabled={part.people.some((p) => p.saved)}
      />
      {f.fields.length > 0 &&
        part.people.map((p, i) => (
          <div key={p.key} className="relative">
            {(part.people.length > 1 || p.saved) && (
              <p className="mb-0.5 text-xs font-medium">
                {one} {i + 1}
                {p.saved && <span className="text-success"> · Registered</span>}
              </p>
            )}
            <PersonFields
              fields={f.fields}
              values={p.values}
              who={`${one} ${i + 1}`}
              disabled={p.saved}
              onChange={(values) =>
                onChange({ people: part.people.map((x) => (x.key === p.key ? { ...x, values } : x)) })
              }
            />
            {part.people.length > 1 && !p.saved && (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="absolute -top-1 right-0 size-6"
                aria-label={`Remove ${f.one} ${i + 1}`}
                onClick={() => onChange({ people: part.people.filter((x) => x.key !== p.key) })}
              >
                <XIcon />
              </Button>
            )}
          </div>
        ))}
      {f.several && (
        <Button
          type="button"
          variant="link"
          className="h-auto justify-self-start px-0 py-0.5"
          onClick={() => onChange({ people: [...part.people, another()] })}
        >
          + Add another {f.one}
        </Button>
      )}
      <p role="alert" className="text-destructive text-[13px] empty:hidden">
        {part.error}
      </p>
    </section>
  );
}
