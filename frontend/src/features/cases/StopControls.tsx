import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import { useResume, useSendMessage, useStaffMessages, useStop, type CaseSummary } from './api';

const failed = (e: Error) => toast.error(e.message);

/**
 * Stop the chatbot for this family. It takes effect at once (the family is told it is not
 * available); then staff choose whether to send one of the agreed messages too. Their later
 * messages are kept, not answered; emergencies still are. Resume hands it back.
 */
type Props = {
  c: CaseSummary;
  /** Choosing which message to send after stopping: kept by the case, not this control. */
  choosing: boolean;
  onChoosing: (on: boolean) => void;
};

export function StopControls({ c, choosing, onChoosing: setChoosing }: Props) {
  const me = useCurrentUser();
  const messages = useStaffMessages(c.programme);
  const stop = useStop(c.id);
  const send = useSendMessage(c.id);
  const resume = useResume(c.id);
  const [chosen, setChosen] = useState('');

  const unanswered = c.since_stop
    ? ` · ${String(c.since_stop)} unanswered message${c.since_stop > 1 ? 's' : ''}`
    : '';
  const notice = c.stopped_at && (
    <span>
      Chatbot stopped by staff · {when(c.stopped_at)}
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
          Chatbot stopped. The family has been told it is not available. Send another message too?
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
                setChoosing(false);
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
              resume.mutateAsync().then(() => setChoosing(false), failed);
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
          <Button size="sm" variant="outline" className="h-7" onClick={() => setChoosing(true)}>
            Send message
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-7"
            onClick={() => resume.mutate(undefined, { onError: failed })}
          >
            Resume
          </Button>
        </span>
      </div>
    );
  }
  return (
    <Button
      size="sm"
      variant="outline"
      className="border-destructive text-destructive hover:bg-danger-bg hover:text-destructive"
      disabled={stop.isPending}
      onClick={() => {
        // Awaited, not mutate()'s onSuccess: this button is gone once the case shows stopped,
        // and TanStack Query skips the callbacks of a control that is no longer there.
        stop
          .mutateAsync(null)
          .then(() => setChoosing(true))
          .catch((e: unknown) => toast.error(`Could not stop: ${(e as Error).message}`));
      }}
    >
      Stop chatbot
    </Button>
  );
}
