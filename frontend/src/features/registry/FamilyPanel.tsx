import { MoreVerticalIcon, XIcon } from 'lucide-react';
import { useState } from 'react';

import { useConfirm } from '@/components/confirm-context';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useCurrentUser } from '@/features/auth/current-user';
import { cn } from '@/lib/utils';

import type { Family, FamilyNumber } from './api';
import { ChildList } from './ChildList';
import type { IssuedCodes } from './CodesDialog';
import { ChildForm, NumberForm } from './InlineForms';
import { accessText, consentText, fmtPhone, registeredOn } from './logic';
import { ProgrammesSection } from './ProgrammesSection';
import { useFamilyActions } from './useFamilyActions';

type Checked = <T>(run: (confirmDuplicate: boolean) => Promise<T>) => Promise<T>;
type Actions = ReturnType<typeof useFamilyActions>;
type Form = { kind: 'child' } | { kind: 'edit'; child: string } | { kind: 'number'; number: string } | null;

const STATE_CLASS: Record<string, string> = {
  active: 'bg-success-bg text-success',
  awaiting_otp: 'bg-secondary text-primary',
  expired: 'bg-warning-bg text-warning',
  disabled: 'bg-danger-bg text-destructive',
};

const LANGUAGE_NAME: Record<string, string> = { en: 'English', ur: 'Urdu' };

/** Everything about one family, beside the list: its number, its children and what can be done. */
export function FamilyPanel({
  f,
  onClose,
  onCodes,
  checked,
}: {
  f: Family;
  onClose: () => void;
  onCodes: (codes: IssuedCodes) => void;
  checked: Checked;
}) {
  const me = useCurrentUser();
  const actions = useFamilyActions();
  const [form, setForm] = useState<Form>(null);
  const canRemove = me.capabilities.remove_family;
  const editing = form?.kind === 'edit' ? f.children.find((c) => c.id === form.child) : undefined;
  const reg = registeredOn(f);
  const closeForm = () => setForm(null);

  return (
    <Card className="gap-0" aria-labelledby="family-panel-title" role="region">
      <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
        <div className="min-w-0">
          <h2 id="family-panel-title" className="text-[15px] font-bold">
            Family of {fmtPhone(f.phone)}
          </h2>
          <p className="text-muted-foreground text-xs">
            Registered{reg && ` ${reg}`}
            {f.registered_by && ` by ${f.registered_by}`}
          </p>
        </div>
        <Button variant="ghost" size="icon" className="size-8 flex-none" aria-label="Close" onClick={onClose}>
          <XIcon />
        </Button>
      </CardHeader>
      <CardContent className="grid gap-4">
        <section aria-label="Number">
          {f.numbers.map((n) => (
            <div key={n.phone} className="py-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <b className="whitespace-nowrap">{fmtPhone(n.phone)}</b>
                {n.relation && <span className="text-muted-foreground text-xs">{n.relation}</span>}
                <Badge className={cn('px-2 py-0 text-[11.5px]', STATE_CLASS[n.state] ?? 'bg-muted')}>
                  {n.state_text}
                </Badge>
                <NumberMenu
                  n={n}
                  actions={actions}
                  canCorrect={canRemove}
                  onCorrect={() => setForm({ kind: 'number', number: n.phone })}
                  family={n.phone === f.phone ? f : undefined}
                />
              </div>
              <p className="text-muted-foreground mt-0.5 text-xs">
                {accessText(n) && `${accessText(n)?.text} · `}
                {consentText(n.consent).replace(/^./, (c) => c.toUpperCase())}
                {n.phone === f.phone && (
                  <>
                    {' · '}Chatbot language:{' '}
                    <span className="text-foreground">
                      {f.language ? LANGUAGE_NAME[f.language] : 'not chosen yet'}
                    </span>
                  </>
                )}
              </p>
            </div>
          ))}
        </section>

        <section aria-labelledby="family-panel-children">
          <h3
            id="family-panel-children"
            className="text-muted-foreground mb-1 text-xs font-bold tracking-wide uppercase"
          >
            Children
          </h3>
          <ChildList
            f={f}
            onCodes={onCodes}
            editing={editing?.id ?? null}
            onEdit={(id) =>
              setForm((o) => (o?.kind === 'edit' && o.child === id ? null : { kind: 'edit', child: id }))
            }
          />
        </section>

        {form && (
          <section aria-labelledby="family-panel-form" className="border-t pt-3">
            <h3
              id="family-panel-form"
              className="text-muted-foreground mb-1.5 text-xs font-bold tracking-wide uppercase"
            >
              {form.kind === 'child' && 'Add a child'}
              {form.kind === 'edit' && `Correct ${editing?.name ?? 'a child'}`}
              {form.kind === 'number' && 'Correct the number'}
            </h3>
            {form.kind === 'child' && (
              <ChildForm family={f} onDone={closeForm} checked={checked} onCodes={onCodes} />
            )}
            {form.kind === 'number' && <NumberForm family={f} phone={form.number} onDone={closeForm} />}
            {editing && (
              <ChildForm key={editing.id} family={f} child={editing} onDone={closeForm} checked={checked} />
            )}
          </section>
        )}

        <ProgrammesSection f={f} onCodes={onCodes} />

        <div className="flex flex-wrap items-center gap-1.5 border-t pt-3">
          <Button
            size="sm"
            variant="outline"
            className="h-7"
            aria-pressed={form?.kind === 'child'}
            onClick={() => setForm((o) => (o?.kind === 'child' ? null : { kind: 'child' }))}
          >
            Add child
          </Button>
          {canRemove && (
            <Button
              size="sm"
              variant="outline"
              className="text-destructive ml-auto h-7"
              onClick={() => void actions.removeFamily(f.phone)}
            >
              Remove family
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function NumberMenu({
  n,
  actions,
  canCorrect,
  onCorrect,
  family,
}: {
  n: FamilyNumber;
  actions: Actions;
  canCorrect: boolean;
  onCorrect: () => void;
  /** Set on the family's main number, which holds the chatbot language. */
  family?: Family;
}) {
  const confirm = useConfirm();
  const other = family?.language === 'ur' ? 'en' : 'ur';
  const switchLanguage = async (f: Family) => {
    const ok = await confirm({
      title: `Change the chatbot to ${LANGUAGE_NAME[other]}?`,
      description:
        'The family chose their language themselves and can change it by writing "urdu" or "english". ' +
        'Only change it for them if they are stuck in a language they cannot read.',
      confirmLabel: `Change to ${LANGUAGE_NAME[other]}`,
    });
    if (ok) actions.setLanguage(f.phone, other);
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="size-6"
          aria-label={`Actions for ${fmtPhone(n.phone)}`}
          title="Actions for this number"
        >
          <MoreVerticalIcon className="size-3.5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        {n.state === 'disabled' ? (
          <DropdownMenuItem onSelect={() => actions.switchOn(n.phone)}>Switch on</DropdownMenuItem>
        ) : (
          <DropdownMenuItem variant="destructive" onSelect={() => void actions.switchOff(n.phone)}>
            Switch off
          </DropdownMenuItem>
        )}
        {family && (
          <DropdownMenuItem onSelect={() => void switchLanguage(family)}>
            Change chatbot language to {LANGUAGE_NAME[other]}
          </DropdownMenuItem>
        )}
        {canCorrect && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={onCorrect}>Correct this number</DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
