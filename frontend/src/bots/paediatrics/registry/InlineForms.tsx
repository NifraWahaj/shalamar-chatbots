import { useId, useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { today } from '@/lib/format';

import { fmtPhone } from './logic';

import { useConfirm } from '@/components/confirm-context';

import { useAddChild, useChangeNumber, useEditChild, type Family, type RegisteredChild } from './api';
import type { IssuedCodes } from './CodesDialog';

type Checked = <T>(run: (confirmDuplicate: boolean) => Promise<T>) => Promise<T>;

function ErrorLine({ error }: { error: string | null }) {
  return (
    <p role="alert" className="text-destructive mt-1 min-h-0 text-[13px] empty:hidden">
      {error}
    </p>
  );
}

/** Add a child to the family, or correct one: the same three fields. */
export function ChildForm({
  family,
  child,
  onDone,
  checked,
  onCodes,
}: {
  family: Family;
  child?: RegisteredChild;
  onDone: () => void;
  checked: Checked;
  /** A new child's own sign-in code, to show once. */
  onCodes?: (codes: IssuedCodes) => void;
}) {
  const add = useAddChild();
  const edit = useEditChild();
  const [name, setName] = useState(child?.name ?? '');
  const [dob, setDob] = useState(child?.dob ?? '');
  const [mr, setMr] = useState(child?.mr ?? '');
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setError(null);
    const body = { family: family.phone, child: { name, dob, mr } };
    try {
      if (child) {
        await checked((confirm_duplicate) => edit.mutateAsync({ ...body, id: child.id, confirm_duplicate }));
      } else {
        const out = await checked((confirm_duplicate) => add.mutateAsync({ ...body, confirm_duplicate }));
        if (out.warnings.length) toast.warning(out.warnings.join(' '));
        if (onCodes && out.code && out.phone && out.code_hours)
          onCodes({
            title: `Code for ${name.trim()}`,
            out: {
              ok: true,
              phone: out.phone,
              code: out.code,
              codes: out.codes,
              code_hours: out.code_hours,
              warnings: [],
            },
          });
      }
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void save();
  };

  const busy = add.isPending || edit.isPending;
  const id = useId();
  return (
    <form onSubmit={submit}>
      <div className="grid grid-cols-[minmax(9.5rem,1fr)_minmax(0,1fr)] gap-1.5">
        <label htmlFor={`${id}-name`} className="col-span-2 grid gap-0.5 text-xs">
          <span className="text-muted-foreground">Child's name</span>
          <Input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name"
          />
        </label>
        <label htmlFor={`${id}-dob`} className="grid gap-0.5 text-xs">
          <span className="text-muted-foreground">Date of birth</span>
          <Input
            id={`${id}-dob`}
            type="date"
            max={today()}
            value={dob}
            onChange={(e) => setDob(e.target.value)}
          />
        </label>
        <label htmlFor={`${id}-mr`} className="grid gap-0.5 text-xs">
          <span className="text-muted-foreground">Child MR number</span>
          <Input id={`${id}-mr`} value={mr} onChange={(e) => setMr(e.target.value)} placeholder="Child MR" />
        </label>
      </div>
      <div className="mt-2 flex gap-1.5">
        <Button type="submit" size="sm" className="h-8" disabled={busy}>
          {child ? 'Save' : 'Add'}
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-8" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <ErrorLine error={error} />
    </form>
  );
}

/**
 * Correct a wrong digit in a family's number.
 *
 * A family has one number, so a wrong digit is not an inconvenience: every code goes to a
 * stranger and the real family cannot be reached at all. Until this went in the only remedy
 * was to remove the family and register them again, losing the children and their history.
 */
export function NumberForm({ family, phone, onDone }: { family: Family; phone: string; onDone: () => void }) {
  const change = useChangeNumber();
  const confirm = useConfirm();
  const [next, setNext] = useState('');
  const [error, setError] = useState<string | null>(null);
  // Named only when there is no doubt which child is meant.
  const only = family.children.length === 1 ? family.children[0] : undefined;

  const save = async () => {
    setError(null);
    const ok = await confirm({
      title: `Change ${fmtPhone(phone)} to ${next.trim()}?`,
      description:
        'The children, their records and the conversation move to the new number. Whoever has the old number is signed out, and every code already sent to it has to be issued again. A backup is kept, and the change is recorded in the Audit Log.',
      confirmLabel: 'Change the number',
      destructive: true,
    });
    if (!ok) return;
    try {
      const out = await change.mutateAsync({ phone, new_phone: next });
      toast.success(`Now ${fmtPhone(out.phone)}. Issue each child's code again: the old one went elsewhere.`);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void save();
  };

  return (
    <form onSubmit={submit}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-muted-foreground text-sm">
          On the record for {only?.name ?? 'this family'}:{' '}
          <b className="text-foreground">{fmtPhone(phone)}</b>. The right number:
        </span>
        <Input
          value={next}
          onChange={(e) => setNext(e.target.value)}
          placeholder="0300 1234567"
          aria-label="The corrected mobile number"
          className="w-44"
        />
        <Button type="submit" size="sm" className="h-9" disabled={change.isPending || !next.trim()}>
          Save
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-9" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <ErrorLine error={error} />
    </form>
  );
}
