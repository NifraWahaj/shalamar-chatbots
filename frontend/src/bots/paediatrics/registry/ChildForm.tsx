import { useId, useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { NumberProgramme } from '@/features/registry/api';
import type { IssuedCodes } from '@/features/registry/codes';
import type { Checked } from '@/features/registry/sections';
import { today } from '@/lib/format';

import { childCodes, useAddChild, useEditChild, type Family, type RegisteredChild } from './api';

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
  section,
  onDone,
  checked,
  onCodes,
}: {
  family: Family;
  child?: RegisteredChild;
  section: NumberProgramme;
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
          onCodes(
            childCodes(`Code for ${name.trim()}`, section, { codes: out.codes, code_hours: out.code_hours }),
          );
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
