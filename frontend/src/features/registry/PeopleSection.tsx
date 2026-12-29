import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { day } from '@/lib/format';
import { cn } from '@/lib/utils';

import {
  useEditPerson,
  useNewCode,
  useRegisterPerson,
  type NumberProgramme,
  type RegisteredPerson,
} from './api';
import { AskFirst } from './AskFirst';
import { issuedCode } from './codes';
import { blank } from './logic';
import { PersonFields } from './PersonFields';
import type { SectionProps } from './sections';

const CODE_CLASS: Record<RegisteredPerson['code_state'], string> = {
  active: 'bg-success-bg text-success',
  waiting: 'bg-secondary text-primary',
  expired: 'bg-warning-bg text-warning',
};

const nameOf = (p: RegisteredPerson) => p.values['name'] || 'This number';

const details = (s: NumberProgramme, p: RegisteredPerson) =>
  s.fields
    .filter((f) => f.id !== 'name' && p.values[f.id])
    .map((f) => `${f.label} ${f.kind === 'date' ? day(p.values[f.id]) : p.values[f.id]}`)
    .join(' · ');

/** A chatbot's people on this number, with their codes: for any chatbot without a view of its own. */
export function PeopleSection({ phone, section: s, onCodes, checked }: SectionProps) {
  const confirm = useConfirm();
  const newCode = useNewCode();
  const [open, setOpen] = useState<string | null>(null); // a person being corrected, or 'add'

  const issue = async (p: RegisteredPerson) => {
    const name = nameOf(p);
    const ok = await confirm({
      title: s.on ? `Issue a new code for ${name}?` : `Turn ${s.name} on again?`,
      description: s.on
        ? 'The current code stops working until the family sends the new one.'
        : `${name} gets a new code to send. Their earlier records are kept.`,
      confirmLabel: 'Issue new code',
    });
    if (!ok) return;
    newCode.mutate(
      { id: p.id, phone, programme: s.programme },
      {
        onSuccess: (out) =>
          onCodes({
            title: `New code for ${name}`,
            codes: [issuedCode(s, out, p.values['name'] ?? '')],
            hours: out.code_hours,
            warnings: out.warnings,
          }),
        onError: (e) => toast.error(e.message),
      },
    );
  };

  return (
    <div className="grid gap-1.5">
      <ul aria-label={`${s.name}: ${s.many}`} className="divide-y">
        {s.people.map((p) => (
          <li key={p.id} className="py-1.5">
            <div className="flex items-start justify-between gap-2">
              <span className="min-w-0">
                <b className="block truncate">{nameOf(p)}</b>
                <span className="text-muted-foreground block text-xs">{details(s, p)}</span>
              </span>
              {s.on && (
                <Badge className={cn('flex-none px-2 py-0 text-[11.5px]', CODE_CLASS[p.code_state])}>
                  {p.code_state_text}
                </Badge>
              )}
            </div>
            <div className="mt-1 flex gap-1.5">
              <Button size="sm" variant="outline" className="h-6 px-2 text-xs" onClick={() => void issue(p)}>
                {s.on ? 'New code' : 'Turn on with a new code'}
              </Button>
              {s.on && s.fields.length > 0 && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-6 px-2 text-xs"
                  aria-expanded={open === p.id}
                  onClick={() => setOpen((o) => (o === p.id ? null : p.id))}
                >
                  Correct details
                </Button>
              )}
            </div>
            {open === p.id && (
              <EditPerson
                phone={phone}
                section={s}
                person={p}
                onDone={() => setOpen(null)}
                checked={checked}
              />
            )}
          </li>
        ))}
      </ul>
      {s.on &&
        s.several &&
        (open === 'add' ? (
          <AddPerson
            phone={phone}
            section={s}
            onCodes={onCodes}
            checked={checked}
            onDone={() => setOpen(null)}
          />
        ) : (
          <Button
            size="sm"
            variant="outline"
            className="h-7 justify-self-start"
            onClick={() => setOpen('add')}
          >
            Add {s.one}
          </Button>
        ))}
    </div>
  );
}

function EditPerson({
  phone,
  section: s,
  person,
  onDone,
  checked,
}: Omit<SectionProps, 'onCodes'> & { person: RegisteredPerson; onDone: () => void }) {
  const edit = useEditPerson();
  const [values, setValues] = useState({ ...blank(s.fields), ...person.values });
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setError(null);
    try {
      await checked((confirm_duplicate) =>
        edit.mutateAsync({ id: person.id, phone, programme: s.programme, values, confirm_duplicate }),
      );
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <SmallForm label="Save" busy={edit.isPending} error={error} onSave={save} onCancel={onDone}>
      <PersonFields fields={s.fields} values={values} onChange={setValues} />
    </SmallForm>
  );
}

/**
 * Someone for a chatbot, on a number already registered. The first time for that chatbot the family
 * is asked and ticked; anyone on the number in another of this staff member's chatbots can be copied.
 */
export function AddPerson({
  phone,
  section: s,
  onCodes,
  checked,
  onDone,
}: SectionProps & { onDone: () => void }) {
  const register = useRegisterPerson();
  const [values, setValues] = useState(() => blank(s.fields));
  const [agreed, setAgreed] = useState(false);
  const [study, setStudy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setError(null);
    try {
      const out = await checked((confirm_duplicate) =>
        register.mutateAsync({
          phone,
          programme: s.programme,
          values,
          relation: '',
          agreed: s.on || agreed,
          study: !s.on && study,
          to_existing: true,
          confirm_duplicate,
        }),
      );
      onCodes({
        title: values['name'] ? `Code for ${values['name'].trim()}` : `Code for ${s.name}`,
        codes: [issuedCode(s, out, values['name'] ?? '')],
        hours: out.code_hours,
        warnings: out.warnings,
      });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <SmallForm
      label="Register and issue code"
      busy={register.isPending || (!s.on && !agreed)}
      error={error}
      onSave={save}
      onCancel={onDone}
    >
      {!s.on && <AskFirst form={s} agreed={agreed} onChange={setAgreed} study={study} onStudy={setStudy} />}
      {s.same_person.length > 0 && (
        <div className="rounded-lg border p-2 text-[13px]">
          <b>Same person?</b>
          <ul className="mt-1 grid gap-1">
            {s.same_person.map((p, i) => (
              <li key={i} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {p.values['name']} <span className="text-muted-foreground text-xs">({p.from})</span>
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-6 px-2 text-xs"
                  aria-label={`Copy ${p.values['name']}'s details`}
                  onClick={() => setValues((v) => ({ ...v, ...p.values }))}
                >
                  Copy details
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {s.fields.length > 0 && <PersonFields fields={s.fields} values={values} onChange={setValues} />}
    </SmallForm>
  );
}

function SmallForm({
  label,
  busy,
  error,
  onSave,
  onCancel,
  children,
}: {
  label: string;
  busy: boolean;
  error: string | null;
  onSave: () => Promise<void>;
  onCancel: () => void;
  children: React.ReactNode;
}) {
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void onSave();
  };
  return (
    <form onSubmit={submit} autoComplete="off" className="mt-1.5 grid gap-2">
      {children}
      <div className="flex gap-1.5">
        <Button type="submit" size="sm" className="h-8" disabled={busy}>
          {label}
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-8" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      <p role="alert" className="text-destructive text-[13px] empty:hidden">
        {error}
      </p>
    </form>
  );
}
