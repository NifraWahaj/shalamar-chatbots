import { MoreVerticalIcon } from 'lucide-react';
import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import type { NumberProgramme } from '@/features/registry/api';
import type { IssuedCodes } from '@/features/registry/codes';
import { day } from '@/lib/format';
import { cn } from '@/lib/utils';

import {
  childCodes,
  useAddChildMr,
  useLinkChild,
  useNewChildCode,
  useRemoveChildMr,
  useUnlinkChild,
  type Family,
  type RegisteredChild,
} from './api';
import { age } from './logic';

const CODE_CLASS: Record<RegisteredChild['code_state'], string> = {
  active: 'bg-success-bg text-success',
  waiting: 'bg-secondary text-primary',
  expired: 'bg-warning-bg text-warning',
};

type Form = { child: string; kind: 'mr' | 'link' } | null;

/**
 * A family's children, youngest first: who they are (name, age, date of birth, MR) and their own
 * sign-in code (bots/paediatrics/src/shalamar_paediatrics/child_codes.py), with a new code, further MR numbers, "same child
 * as" and correcting the name or date of birth from the child's menu.
 */
export function ChildList({
  f,
  section,
  onCodes,
  onEdit,
  editing,
}: {
  f: Family;
  section: NumberProgramme;
  onCodes: (codes: IssuedCodes) => void;
  onEdit: (id: string) => void;
  editing: string | null;
}) {
  const confirm = useConfirm();
  const newCode = useNewChildCode();
  const removeMr = useRemoveChildMr();
  const unlink = useUnlinkChild();
  const [form, setForm] = useState<Form>(null);
  const failed = (e: Error) => toast.error(e.message);

  const issue = async (c: RegisteredChild) => {
    const ok = await confirm({
      title: `Issue a new code for ${c.name}?`,
      description: `${c.name}'s current code stops working until the family sends the new one.`,
      confirmLabel: 'Issue new code',
    });
    if (ok)
      newCode.mutate(
        { id: c.id, family: f.phone },
        { onSuccess: (out) => onCodes(childCodes(`New code for ${c.name}`, section, out)), onError: failed },
      );
  };

  return (
    <ul aria-label="Children" className="divide-y">
      {f.children.map((c) => (
        <li key={c.id} className={cn('py-2', editing === c.id && 'bg-[#F0F7F3]')}>
          <div className="grid grid-cols-[minmax(0,1fr)_auto_24px] items-center gap-x-2">
            <span className="min-w-0">
              <span className="flex items-baseline gap-1.5">
                <b className={cn('truncate', !c.on_record && 'font-normal')}>{c.name}</b>
                <span className="text-muted-foreground text-xs whitespace-nowrap">{age(c.months)}</span>
              </span>
              <span className="text-muted-foreground block text-xs tabular-nums">
                {c.dob ? `Born ${day(c.dob)}` : 'Date of birth unknown'} · {c.mr || 'no MR yet'}
              </span>
            </span>
            <span className="flex items-center gap-1.5">
              <Badge className={cn('flex-none px-2 py-0 text-[11.5px]', CODE_CLASS[c.code_state])}>
                {c.code_state_text}
              </Badge>
              {c.code_state === 'expired' && (
                <Button
                  size="sm"
                  variant="outline"
                  className="border-primary text-primary h-6 px-2 text-[11.5px]"
                  onClick={() => void issue(c)}
                >
                  New code
                </Button>
              )}
            </span>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-6"
                  aria-label={`Actions for ${c.name}`}
                  title="Actions for this child"
                >
                  <MoreVerticalIcon className="size-3.5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => onEdit(c.id)}>
                  Correct name or date of birth
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => void issue(c)}>New code</DropdownMenuItem>
                <DropdownMenuItem onSelect={() => setForm({ child: c.id, kind: 'mr' })}>
                  Add MR number
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => setForm({ child: c.id, kind: 'link' })}>
                  Same child as…
                </DropdownMenuItem>
                {(c.more_mrs.length > 0 || c.same_as) && <DropdownMenuSeparator />}
                {c.more_mrs.map((mr) => (
                  <DropdownMenuItem
                    key={mr}
                    variant="destructive"
                    onSelect={() => removeMr.mutate({ id: c.id, family: f.phone, mr }, { onError: failed })}
                  >
                    Remove {mr}
                  </DropdownMenuItem>
                ))}
                {c.same_as && (
                  <DropdownMenuItem
                    variant="destructive"
                    onSelect={() => unlink.mutate({ id: c.id, family: f.phone }, { onError: failed })}
                  >
                    Remove same-child link
                  </DropdownMenuItem>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          {(c.more_mrs.length > 0 || c.same_as_name) && (
            <div className="text-muted-foreground text-xs">
              {c.more_mrs.length > 0 && `Also ${c.more_mrs.join(', ')}`}
              {c.more_mrs.length > 0 && c.same_as_name && ' · '}
              {c.same_as_name && `Same child as ${c.same_as_name}`}
            </div>
          )}
          {form?.child === c.id && (
            <ChildFieldForm kind={form.kind} family={f} child={c} onDone={() => setForm(null)} />
          )}
        </li>
      ))}
    </ul>
  );
}

/** One field for one child: another MR number, or the MR number of the same child's other record. */
function ChildFieldForm({
  kind,
  family,
  child,
  onDone,
}: {
  kind: 'mr' | 'link';
  family: Family;
  child: RegisteredChild;
  onDone: () => void;
}) {
  const addMr = useAddChildMr();
  const link = useLinkChild();
  const [value, setValue] = useState('');
  const [error, setError] = useState<string | null>(null);
  const label =
    kind === 'mr' ? `Another MR number for ${child.name}` : `MR number of ${child.name}'s other record`;

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    setError(null);
    const done = { onSuccess: onDone, onError: (err: Error) => setError(err.message) };
    if (kind === 'mr') addMr.mutate({ id: child.id, family: family.phone, mr: value.trim() }, done);
    else link.mutate({ id: child.id, family: family.phone, same_as: value.trim() }, done);
  };

  return (
    <form onSubmit={submit} className="mt-1">
      <div className="flex gap-1.5">
        <Input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={kind === 'mr' ? 'MR-20411' : 'MR of the other record'}
          aria-label={label}
          className="h-7 text-[13px]"
        />
        <Button type="submit" size="sm" className="h-7" disabled={addMr.isPending || link.isPending}>
          {kind === 'mr' ? 'Add' : 'Link'}
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-7" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <p role="alert" className="text-destructive mt-1 text-[12px] empty:hidden">
        {error}
      </p>
    </form>
  );
}
