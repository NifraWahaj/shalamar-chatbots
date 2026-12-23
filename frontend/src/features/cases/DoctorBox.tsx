import { useState, type SubmitEventHandler } from 'react';

import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { useCurrentUser } from '@/features/auth/current-user';

import { useDoctorEnd, useDoctorMessage, type CaseSummary } from './api';

/** A doctor writing to the family of any programme's case (the shared action, src/shalamar/staff_actions.py). */
export function DoctorBox({ c }: { c: CaseSummary }) {
  const me = useCurrentUser();
  const send = useDoctorMessage(c.id);
  const end = useDoctorEnd(c.id);
  const [text, setText] = useState('');
  // While a doctor is talking, the chatbot is silent for 15 minutes after their last message.
  const talking = c.doctor != null && new Date(c.doctor.until) > new Date();
  if (!me.capabilities.act_on_cases) return null;
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    send.mutate(text, { onSuccess: () => setText('') });
  };
  return (
    <form onSubmit={submit} className="bg-card mt-3 rounded-xl border p-3">
      <b className="block">Message the family</b>
      <span className="text-muted-foreground block text-xs">
        Sent on WhatsApp as “Shalamar Hospital”, without your name.
        {talking && ' The chatbot is paused while you talk; End chat hands the family back to it.'}
      </span>
      <Textarea
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Type a message to the family"
        aria-label="Message to the family"
        className="mt-2 bg-white"
      />
      <div className="mt-2 flex items-center gap-2">
        <Button type="submit" size="sm" disabled={send.isPending}>
          Send
        </Button>
        {talking && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={end.isPending}
            onClick={() => end.mutate()}
          >
            End chat
          </Button>
        )}
        {send.isError && (
          <span role="alert" className="text-destructive text-[13px]">
            {send.error.message}
          </span>
        )}
      </div>
    </form>
  );
}
