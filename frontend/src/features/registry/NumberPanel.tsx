import { MoreVerticalIcon, XIcon } from 'lucide-react';
import { useState } from 'react';

import { ownOr } from '@/features/parts/own';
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

import { useNumber, type NumberProgramme, type RegisteredNumber } from './api';
import type { IssuedCodes } from './codes';
import { consentText, fmtPhone, registeredOn } from './logic';
import { NumberForm } from './NumberForm';
import { AddPerson, PeopleSection } from './PeopleSection';
import type { Checked } from './sections';
import { useNumberActions } from './useNumberActions';

type Actions = ReturnType<typeof useNumberActions>;

const STATE: Record<string, { text: string; className: string }> = {
  active: { text: 'Active', className: 'bg-success-bg text-success' },
  awaiting_otp: { text: 'Waiting for code', className: 'bg-secondary text-primary' },
  disabled: { text: 'Switched off', className: 'bg-danger-bg text-destructive' },
};
const LANGUAGE_NAME: Record<string, string> = { en: 'English', ur: 'Urdu' };

/** Everything about one number, beside the list: each chatbot's people on it and what can be done. */
export function NumberPanel({
  phone,
  onClose,
  onCodes,
  onChanged,
  checked,
}: {
  phone: string;
  onClose: () => void;
  onCodes: (codes: IssuedCodes) => void;
  onChanged: (phone: string) => void;
  checked: Checked;
}) {
  const me = useCurrentUser();
  const actions = useNumberActions();
  const number = useNumber(phone);
  const [correcting, setCorrecting] = useState(false);
  const { correct_number: canCorrect, remove_family: canRemove } = me.capabilities;
  const n = number.data;
  const on = n?.programmes.filter((p) => p.on).length ?? 0;

  return (
    <Card className="gap-0" aria-labelledby="number-panel-title" role="region">
      <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
        <div className="min-w-0">
          <h2 id="number-panel-title" className="text-[15px] font-bold">
            Family of {fmtPhone(phone)}
          </h2>
          {n?.registered && (
            <p className="text-muted-foreground text-xs">
              Registered {registeredOn(n.registered_at)}
              {n.registered_by && ` by ${n.registered_by}`}
            </p>
          )}
        </div>
        <Button variant="ghost" size="icon" className="size-8 flex-none" aria-label="Close" onClick={onClose}>
          <XIcon />
        </Button>
      </CardHeader>
      <CardContent className="grid gap-4">
        {number.isError ? (
          <p role="alert" className="text-destructive text-sm">
            {number.error.message}
          </p>
        ) : !n ? (
          <p className="text-muted-foreground text-xs">Loading…</p>
        ) : !n.registered ? (
          <p className="text-sm">This number is not registered.</p>
        ) : (
          <>
            <section aria-label="Number">
              <div className="flex flex-wrap items-center gap-1.5">
                <b className="whitespace-nowrap">{fmtPhone(n.phone)}</b>
                {n.relation && <span className="text-muted-foreground text-xs">{n.relation}</span>}
                <Badge className={cn('px-2 py-0 text-[11.5px]', STATE[n.state]?.className ?? 'bg-muted')}>
                  {STATE[n.state]?.text ?? n.state}
                </Badge>
                <NumberMenu
                  n={n}
                  actions={actions}
                  canCorrect={canCorrect}
                  onCorrect={() => setCorrecting(true)}
                />
              </div>
              <p className="text-muted-foreground mt-0.5 text-xs">
                Chatbot language:{' '}
                <span className="text-foreground">
                  {n.language ? LANGUAGE_NAME[n.language] : 'not chosen yet'}
                </span>
              </p>
              {n.elsewhere && (
                <p className="text-muted-foreground mt-0.5 text-xs">
                  This number also uses another Shalamar chatbot.
                </p>
              )}
              {correcting && (
                <div className="mt-2">
                  <NumberForm phone={n.phone} onDone={() => setCorrecting(false)} onChanged={onChanged} />
                </div>
              )}
            </section>

            {n.programmes.map((s) => (
              <ChatbotSection
                key={s.programme}
                phone={n.phone}
                s={s}
                canStop={s.on && (on > 1 || n.elsewhere)}
                actions={actions}
                onCodes={onCodes}
                checked={checked}
              />
            ))}

            {canRemove && (
              <div className="flex border-t pt-3">
                {n.elsewhere ? (
                  <p className="text-muted-foreground text-xs">
                    Only staff who work in every chatbot this family uses can remove it.
                  </p>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    className="text-destructive ml-auto h-7"
                    onClick={() => void actions.removeFamily(n.phone, onClose)}
                  >
                    Remove family
                  </Button>
                )}
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

/** The chatbot's own part of a number's page, or the shared one. */
const View = ownOr((pages) => pages.registrySection, PeopleSection);

/** One chatbot on this number: its people, or, when the number does not use it yet, adding it. */
function ChatbotSection({
  phone,
  s,
  canStop,
  actions,
  onCodes,
  checked,
}: {
  phone: string;
  s: NumberProgramme;
  canStop: boolean;
  actions: Actions;
  onCodes: (codes: IssuedCodes) => void;
  checked: Checked;
}) {
  const [adding, setAdding] = useState(false);
  const id = `number-${s.programme}`;
  const props = { phone, section: s, onCodes, checked };
  return (
    <section aria-labelledby={id} className="grid gap-1.5 border-t pt-3">
      <div className="flex items-baseline justify-between gap-2">
        <h3 id={id} className="text-sm font-bold">
          {s.name}
          {s.on && (
            <span className="text-muted-foreground ml-2 text-xs font-normal">{consentText(s.consent)}</span>
          )}
        </h3>
        {canStop && (
          <Button
            size="sm"
            variant="ghost"
            className="text-destructive h-6 px-2 text-xs"
            aria-label={`Stop ${s.name}`}
            onClick={() => void actions.stopChatbot(phone, s.programme, s.name)}
          >
            Stop
          </Button>
        )}
      </div>
      {s.failed ? (
        <p role="alert" className="text-destructive text-[13px]">
          Could not load this chatbot&apos;s records. Try again.
        </p>
      ) : s.on ? (
        <View programme={s.programme} {...props} />
      ) : s.people.length > 0 ? (
        <>
          <p className="text-muted-foreground text-xs">Chatbot stopped for this number.</p>
          <PeopleSection {...props} />
        </>
      ) : adding ? (
        <AddPerson {...props} onDone={() => setAdding(false)} />
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-muted-foreground text-xs">Chatbot not used on this number.</span>
          <Button size="sm" variant="outline" className="h-7" onClick={() => setAdding(true)}>
            Add {s.name}
          </Button>
        </div>
      )}
    </section>
  );
}

function NumberMenu({
  n,
  actions,
  canCorrect,
  onCorrect,
}: {
  n: RegisteredNumber;
  actions: Actions;
  canCorrect: boolean;
  onCorrect: () => void;
}) {
  const confirm = useConfirm();
  const other = n.language === 'ur' ? 'en' : 'ur';
  const switchLanguage = async () => {
    const ok = await confirm({
      title: `Change the chatbot to ${LANGUAGE_NAME[other]}?`,
      description:
        'The family chose their language themselves and can change it by writing "urdu" or "english". ' +
        'Only change it for them if they are stuck in a language they cannot read.',
      confirmLabel: `Change to ${LANGUAGE_NAME[other]}`,
    });
    if (ok) actions.setLanguage(n.phone, other);
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="size-6"
          aria-label={`Actions for ${fmtPhone(n.phone)}`}
          title="Number actions"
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
        <DropdownMenuItem onSelect={() => void switchLanguage()}>
          Change chatbot language to {LANGUAGE_NAME[other]}
        </DropdownMenuItem>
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
