import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { AppLink } from '@/components/layout/AppLink';
import { PageHeader } from '@/components/layout/PageHeader';
import { StatusDot } from '@/components/StatusDot';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { usePause, useResume, useSystemStatus, type Paused, type SystemStatus } from '@/features/system/api';
import { pauseReason } from '@/features/system/summary';
import { when } from '@/lib/format';

const MAX_NOTE = 300;
const showError = (e: Error) => toast.error(e.message);

/** Chatbot availability (administrators): pause the chatbot for every family, or turn it back on. */
export function AvailabilityPage() {
  const status = useSystemStatus();
  const pause = status.data?.pause;
  return (
    <>
      <PageHeader title="Chatbot availability" />
      <div className="mx-auto grid max-w-[760px] gap-5 p-5">
        {status.isPending ? (
          <p className="text-muted-foreground text-xs">Loading…</p>
        ) : status.isError ? (
          <p role="alert" className="text-destructive text-sm">
            {status.error.message}
          </p>
        ) : pause?.paused ? (
          <PausedCard paused={pause.paused} />
        ) : (
          <PauseForm reasons={pause?.reasons ?? []} />
        )}
        <p className="text-muted-foreground text-xs">
          Every pause and resume is recorded in the{' '}
          <AppLink href="/audit" className="text-primary underline underline-offset-2 hover:no-underline">
            Audit Log
          </AppLink>
          , with who did it and why.
        </p>
      </div>
    </>
  );
}

function PausedCard({ paused }: { paused: Paused }) {
  const resume = useResume();
  const confirm = useConfirm();
  return (
    <Card className="border-danger-line gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-[15px]">
          <StatusDot state="fail" />
          Paused for all families
        </CardTitle>
        <CardDescription className="text-[13px]">
          Since {when(paused.at)}, by {paused.by}.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3 text-[13px]">
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1">
          <dt className="text-muted-foreground">Reason</dt>
          <dd>{pauseReason(paused)}</dd>
          <dt className="text-muted-foreground">Families who wrote</dt>
          <dd>
            {paused.wrote === 0
              ? 'None yet.'
              : `${paused.wrote}: each is told it is not available whenever they write, and is told when it is back on.`}
          </dd>
        </dl>
        <div>
          <Button
            disabled={resume.isPending}
            onClick={async () => {
              const ok = await confirm({
                title: 'Turn the chatbot back on for all families?',
                description: 'Those who wrote while it was paused are told it is available again.',
                confirmLabel: 'Turn back on',
              });
              if (ok) {
                resume.mutate(undefined, {
                  onSuccess: (r) =>
                    toast.success(
                      `The chatbot is back on. ${r.told} ${r.told === 1 ? 'family was' : 'families were'} told.`,
                    ),
                  onError: showError,
                });
              }
            }}
          >
            Turn back on for everyone
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function PauseForm({ reasons }: { reasons: SystemStatus['pause']['reasons'] }) {
  const pause = usePause();
  const confirm = useConfirm();
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const chosen = reasons.find((r) => r.id === reason);

  const pauseNow = async () => {
    const ok = await confirm({
      title: 'Pause the chatbot for ALL families?',
      description:
        'Anyone who writes is told it is not available, each time they write; emergencies are still answered; check-ins and medicine reminders wait. Recorded in the Audit Log.',
      confirmLabel: 'Pause for everyone',
      destructive: true,
    });
    if (!ok) return;
    pause.mutate(
      { reason, note: note.trim() },
      {
        onSuccess: () => {
          setReason('');
          setNote('');
          toast.success('The chatbot is paused for all families.');
        },
        onError: showError,
      },
    );
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!chosen) {
      setProblem('Choose a reason for pausing.');
    } else if (chosen.needs_note && !note.trim()) {
      setProblem('Say why the chatbot is being paused.');
    } else {
      setProblem(null);
      void pauseNow();
    }
  };

  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-[15px]">
          <StatusDot state="ok" />
          Running for all families
        </CardTitle>
        <CardDescription className="text-[13px]">
          Pause it when families should not rely on it: while it is paused, a family who writes is told each
          time that it is not available, with Shalamar&apos;s number. Emergencies are still answered. Families
          are never told the reason.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-3" noValidate>
          <fieldset className="grid gap-1.5" aria-invalid={problem !== null && !chosen}>
            <legend className="mb-1 text-sm font-medium">Reason</legend>
            {reasons.map((r) => (
              <label key={r.id} className="flex items-center gap-2 text-[13px]">
                <input
                  type="radio"
                  name="reason"
                  value={r.id}
                  checked={reason === r.id}
                  onChange={() => {
                    setReason(r.id);
                    setProblem(null);
                  }}
                  className="accent-primary"
                />
                {r.label}
              </label>
            ))}
          </fieldset>
          <div className="grid gap-1.5">
            <Label htmlFor="pause-note">Note {chosen?.needs_note ? '(required)' : '(optional)'}</Label>
            <Textarea
              id="pause-note"
              value={note}
              maxLength={MAX_NOTE}
              onChange={(e) => {
                setNote(e.target.value);
                setProblem(null);
              }}
              placeholder="Note for staff"
              aria-invalid={problem !== null && Boolean(chosen?.needs_note) && !note.trim()}
            />
          </div>
          {problem && (
            <p role="alert" className="text-destructive text-xs">
              {problem}
            </p>
          )}
          <div>
            <Button type="submit" variant="destructive" disabled={pause.isPending}>
              Pause for everyone
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
