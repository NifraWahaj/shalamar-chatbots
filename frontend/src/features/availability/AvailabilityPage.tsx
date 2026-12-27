import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { AppLink } from '@/components/layout/AppLink';
import { PageHeader } from '@/components/layout/PageHeader';
import { useCurrentUser } from '@/features/auth/current-user';
import { StatusDot } from '@/components/StatusDot';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import {
  usePause,
  useResume,
  useSystemStatus,
  type ChatbotPause,
  type Paused,
  type SystemStatus,
} from '@/features/system/api';
import { pauseReason } from '@/features/system/summary';
import { when } from '@/lib/format';

const MAX_NOTE = 300;
const showError = (e: Error) => toast.error(e.message);

/**
 * Chatbot availability: pause a chatbot for every family, or turn it back on. Staff see the chatbots
 * they work in; only those who work in every one can pause or resume all of them at once.
 */
export function AvailabilityPage() {
  const me = useCurrentUser();
  const status = useSystemStatus();
  const pause = status.data?.pause;
  const chatbots = pause?.chatbots ?? [];
  const mine = chatbots.filter((one) => me.every_programme || me.programmes.includes(one.programme));
  const every = mine.length === chatbots.length;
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
        ) : (
          <>
            {pause?.paused && <PausedCard paused={pause.paused} mayResume={every} />}
            {mine.map(
              (one) =>
                one.paused && <PausedCard key={one.programme} paused={one.paused} only={one} mayResume />,
            )}
            {!pause?.paused && (every || mine.some((one) => !one.paused)) && (
              <PauseForm reasons={pause?.reasons ?? []} chatbots={mine} every={every} />
            )}
          </>
        )}
        <p className="text-muted-foreground text-xs">
          Every pause and resume is recorded in the{' '}
          {me.capabilities.read_audit ? (
            <AppLink href="/audit" className="text-primary underline underline-offset-2 hover:no-underline">
              Audit Log
            </AppLink>
          ) : (
            'Audit Log'
          )}
          , with who did it and why.
        </p>
      </div>
    </>
  );
}

/** Every chatbot paused, or `only` this one. */
function PausedCard({
  paused,
  only,
  mayResume,
}: {
  paused: Paused;
  only?: ChatbotPause;
  mayResume: boolean;
}) {
  const resume = useResume();
  const confirm = useConfirm();
  return (
    <Card className="border-danger-line gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-[15px]">
          <StatusDot state="fail" />
          {only ? `${only.name}: paused for all families` : 'Paused for all families'}
        </CardTitle>
        <CardDescription className="text-[13px]">
          Since {when(paused.at)}, by {paused.by}.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3 text-[13px]">
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1">
          <dt className="text-muted-foreground">Reason</dt>
          <dd>{pauseReason(paused)}</dd>
          {paused.finishing && (
            <>
              <dt className="text-muted-foreground">Checks in progress</dt>
              <dd>Families in the middle of a check can finish it.</dd>
            </>
          )}
          <dt className="text-muted-foreground">Families who sent messages</dt>
          <dd>
            {paused.wrote === 0
              ? 'None.'
              : `${paused.wrote}: each is told it is not available when they write, and is told when it is available again.`}
          </dd>
        </dl>
        {mayResume ? (
          <div>
            <Button
              disabled={resume.isPending}
              onClick={async () => {
                const ok = await confirm({
                  title: `Turn the ${only ? `${only.name} ` : ''}chatbot back on for all families?`,
                  description: 'Families who wrote during the pause are told it is available again.',
                  confirmLabel: 'Turn back on',
                });
                if (ok) {
                  resume.mutate(only?.programme ?? '', {
                    onSuccess: (r) =>
                      toast.success(
                        `The ${only ? `${only.name} ` : ''}chatbot is back on. ${r.told} ${r.told === 1 ? 'family was' : 'families were'} told.`,
                      ),
                    onError: showError,
                  });
                }
              }}
            >
              {only ? `Turn ${only.name} back on` : 'Turn back on for everyone'}
            </Button>
          </div>
        ) : (
          <p>Only staff who work in every chatbot can turn them all back on.</p>
        )}
      </CardContent>
    </Card>
  );
}

type PauseFormProps = {
  reasons: SystemStatus['pause']['reasons'];
  chatbots: ChatbotPause[];
  /** Whether they may pause every chatbot at once. */
  every: boolean;
};

function PauseForm({ reasons, chatbots, every }: PauseFormProps) {
  const pause = usePause();
  const confirm = useConfirm();
  const running = chatbots.filter((one) => !one.paused);
  const several = chatbots.length > 1;
  const [which, setWhich] = useState('');
  const only = running.find((one) => one.programme === which) ?? (every ? undefined : running[0]);
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const chosen = reasons.find((r) => r.id === reason);

  const pauseNow = async () => {
    const ok = await confirm({
      title: only
        ? `Pause the ${only.name} chatbot for ALL families?`
        : several
          ? 'Pause EVERY chatbot for ALL families?'
          : 'Pause the chatbot for ALL families?',
      description:
        'Anyone who writes is told it is not available, each time they write, with what to do in an emergency. An emergency they write is not detected, and staff get no emergency alert. Check-ins and medicine reminders wait. Recorded in the Audit Log.',
      confirmLabel: only ? `Pause ${only.name}` : 'Pause for everyone',
      destructive: true,
    });
    if (!ok) return;
    pause.mutate(
      { reason, note: note.trim(), programme: only?.programme ?? '' },
      {
        onSuccess: () => {
          setWhich('');
          setReason('');
          setNote('');
          toast.success(`The ${only ? `${only.name} ` : ''}chatbot is paused for all families.`);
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
      setProblem('Enter the reason for pausing.');
    } else {
      setProblem(null);
      void pauseNow();
    }
  };

  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-[15px]">
          <StatusDot state={running.length ? 'ok' : 'fail'} />
          {running.length === chatbots.length
            ? 'Running for all families'
            : running.length
              ? `Running for all families: ${running.map((one) => one.name).join(', ')}`
              : 'Pause every chatbot at once'}
        </CardTitle>
        <CardDescription className="text-[13px]">
          Pause it when families should not rely on it: while it is paused, a family who writes is told each
          time that it is not available, with Shalamar&apos;s number and what to do in an emergency. An
          emergency they write is not detected, and staff get no emergency alert. Families are never told the
          reason.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-3" noValidate>
          {several && (
            <fieldset className="grid gap-1.5">
              <legend className="mb-1 text-sm font-medium">Chatbot</legend>
              {[...(every ? [{ programme: '', name: 'All chatbots' }] : []), ...running].map((one) => (
                <label key={one.programme} className="flex items-center gap-2 text-[13px]">
                  <input
                    type="radio"
                    name="which"
                    checked={(only?.programme ?? '') === one.programme}
                    onChange={() => setWhich(one.programme)}
                    className="accent-primary"
                  />
                  {one.name}
                </label>
              ))}
            </fieldset>
          )}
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
              {only ? `Pause ${only.name} for everyone` : 'Pause for everyone'}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
