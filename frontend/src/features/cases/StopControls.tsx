import { Slot } from 'radix-ui';
import { useState, type ReactNode } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import {
  useFamilyChatbots,
  useResume,
  useSendMessage,
  useStaffMessages,
  useStop,
  type CaseSummary,
} from './api';

const failed = (e: Error) => toast.error(e.message);

/** Which chatbots were just stopped, while staff choose a message to send. */
export type Choosing = 'one' | 'all' | null;

/**
 * Stop the chatbot for this family: this case's own or, when they use others too, all of them. It takes effect at once (the family is told it is not
 * available); then staff choose whether to send one of the agreed messages too. Their later
 * messages are kept, not answered, an emergency included. Resume hands it back.
 */
type Props = {
  c: CaseSummary;
  /** Choosing which message to send after stopping: kept by the case, not this control. */
  choosing: Choosing;
  onChoosing: (which: Choosing) => void;
};

export function StopControls({ c, choosing, onChoosing: setChoosing }: Props) {
  const me = useCurrentUser();
  const messages = useStaffMessages(c.programme);
  const stop = useStop(c.id);
  const send = useSendMessage(c.id);
  const resume = useResume(c.id);
  const chatbots = useFamilyChatbots(c.id, me.capabilities.act_on_cases).data ?? [];
  const own = chatbots.find((b) => b.programme === c.programme);
  const others = chatbots.filter((b) => b !== own);
  const [chosen, setChosen] = useState('');

  const resumeNow = (every: boolean) =>
    resume.mutate(every, { onSuccess: () => setChoosing(null), onError: failed });
  const stopNow = (every: boolean) => {
    // Awaited, not mutate()'s onSuccess: this button is gone once the case shows stopped,
    // and TanStack Query skips the callbacks of a control that is no longer there.
    stop
      .mutateAsync(every)
      .then(() => setChoosing(every ? 'all' : 'one'))
      .catch((e: unknown) => toast.error(`Could not stop: ${(e as Error).message}`));
  };

  const unanswered = c.since_stop
    ? ` · ${String(c.since_stop)} unanswered message${c.since_stop > 1 ? 's' : ''}`
    : '';
  const notice = c.stopped_at && (
    <span>
      {own && others.length > 0 ? `${own.name} chatbot` : 'Chatbot'} stopped by staff · {when(c.stopped_at)}
      {me.capabilities.act_on_cases && unanswered}
    </span>
  );

  if (!me.capabilities.act_on_cases) {
    return notice ? (
      <div className="bg-danger-bg text-destructive rounded-lg px-3 py-2 text-[13px]">{notice}</div>
    ) : null;
  }
  if (c.stopped_at && choosing) {
    return (
      <fieldset className="border-danger-line bg-danger-bg/50 rounded-lg border p-3 text-[13px]">
        <legend className="px-1 font-semibold">
          {choosing === 'all'
            ? `Stopped: ${names(chatbots)}.`
            : own && others.length > 0
              ? `${own.name} chatbot stopped.`
              : 'Chatbot stopped.'}{' '}
          The family has been told it is not available. Send another message too?
        </legend>
        <label className="flex items-start gap-2 py-1">
          <input
            type="radio"
            name="staff-message"
            checked={chosen === ''}
            onChange={() => setChosen('')}
            className="mt-1"
          />
          No other message, keep it stopped
        </label>
        {messages.data?.map((m) => (
          <label key={m.id} className="flex items-start gap-2 py-1">
            <input
              type="radio"
              name="staff-message"
              checked={chosen === m.id}
              onChange={() => setChosen(m.id)}
              className="mt-1"
            />
            <span>
              {m.label}
              <span className="text-muted-foreground block text-xs">{m.text}</span>
            </span>
          </label>
        ))}
        <div className="mt-2 flex gap-2">
          <Button
            size="sm"
            variant="destructive"
            disabled={send.isPending}
            onClick={() => {
              const done = () => {
                setChoosing(null);
                setChosen('');
              };
              if (chosen) send.mutate(chosen, { onSuccess: done, onError: failed });
              else done();
            }}
          >
            Confirm
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              resume.mutateAsync(choosing === 'all').then(() => setChoosing(null), failed);
            }}
          >
            Cancel and resume
          </Button>
        </div>
      </fieldset>
    );
  }
  if (c.stopped_at) {
    return (
      <div className="bg-danger-bg text-destructive flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 text-[13px]">
        {notice}
        <span className="flex gap-1.5">
          <Button size="sm" variant="outline" className="h-7" onClick={() => setChoosing('one')}>
            Send message
          </Button>
          <OneOrAll
            action="Resume"
            own={own?.name}
            all={others.some((b) => b.stopped) ? names(chatbots.filter((b) => b === own || b.stopped)) : ''}
            onPick={resumeNow}
          >
            <Button size="sm" variant="outline" className="h-7" disabled={resume.isPending}>
              Resume
            </Button>
          </OneOrAll>
        </span>
      </div>
    );
  }
  return (
    <OneOrAll
      action="Stop"
      own={own?.name}
      all={others.some((b) => !b.stopped) ? names(chatbots) : ''}
      onPick={stopNow}
    >
      <Button
        size="sm"
        variant="outline"
        className="border-destructive text-destructive hover:bg-danger-bg hover:text-destructive"
        disabled={stop.isPending}
      >
        Stop chatbot
      </Button>
    </OneOrAll>
  );
}

const names = (chatbots: { name: string }[]) => chatbots.map((b) => b.name).join(', ');

type OneOrAllProps = {
  action: 'Stop' | 'Resume';
  own: string | undefined;
  /** The names of all that would be stopped or resumed; empty when there is only this one. */
  all: string;
  onPick: (every: boolean) => void;
  /** The button. */
  children: ReactNode;
};

/** A button that acts at once, or asks "this one or all?" when the family uses other chatbots too. */
function OneOrAll({ action, own, all, onPick, children }: OneOrAllProps) {
  if (!own || !all) return <Slot.Root onClick={() => onPick(false)}>{children}</Slot.Root>;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>{children}</DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => onPick(false)}>
          {action} {own} only
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => onPick(true)}>
          {action} all ({all})
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
