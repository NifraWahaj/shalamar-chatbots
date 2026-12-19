import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { when } from '@/lib/format';

import { useAnnouncements, usePreview, useSend, type AudienceIn } from './api';

const MAX_TEXT = 600;

/** Hospital announcements: a notice to every registered family. */
export function AnnouncementsPage() {
  return (
    <>
      <PageHeader title="Hospital announcements" />
      <div className="mx-auto grid max-w-[1100px] gap-5 p-5 min-[900px]:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Compose />
        <History />
      </div>
    </>
  );
}

function Compose() {
  const send = useSend();
  const confirm = useConfirm();
  const [kind, setKind] = useState('');
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const target: AudienceIn = { audience: 'all', family: '', child_id: '' };
  const reach = usePreview(target);

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void sendNow();
  };

  const sendNow = async () => {
    setError(null);
    if (!text.trim()) {
      setError('Write the message.');
      return;
    }
    const ok = await confirm({
      title: 'Send this announcement now?',
      description: `It goes to ${reach.data?.sent ?? 0} of ${reach.data?.total ?? 0} families now. It cannot be taken back.`,
      confirmLabel: 'Send',
    });
    if (!ok) return;
    send.mutate(
      { ...target, kind, text },
      {
        onSuccess: (out) => {
          toast.success(`Sent to ${out.sent} of ${out.total} families.`);
          setText('');
        },
        onError: (err) => setError(err.message),
      },
    );
  };

  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="text-[15px]">Send a hospital notice</CardTitle>
        <CardDescription className="text-[13px]">
          Goes to every registered family, marked as a Shalamar Hospital notice.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 text-[13px]">
          <div className="grid gap-1.5">
            <Label htmlFor="announcement-heading">Heading (optional)</Label>
            <Input
              id="announcement-heading"
              value={kind}
              maxLength={40}
              onChange={(e) => setKind(e.target.value)}
              placeholder="Vaccination campaign"
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="announcement-text">Message</Label>
            <Textarea
              id="announcement-text"
              value={text}
              maxLength={MAX_TEXT}
              rows={5}
              onChange={(e) => setText(e.target.value)}
            />
            <span className="text-muted-foreground text-xs">
              {text.length} of {MAX_TEXT} characters.
            </span>
          </div>

          {reach.data && (
            <div className="bg-muted/50 rounded-md p-3 text-xs" aria-live="polite">
              <b className="text-[13px]">
                Reaches {reach.data.sent} of {reach.data.total} families now
              </b>
              <ul className="text-muted-foreground mt-1 grid gap-0.5">
                {reach.data.breakdown.map((b) => (
                  <li key={b.status}>
                    {b.count} · {b.text}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <p role="alert" className="text-destructive text-[13px] empty:hidden">
            {error}
          </p>
          <div>
            <Button type="submit" disabled={send.isPending}>
              Send announcement
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function History() {
  const list = useAnnouncements();
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="text-[15px]">Sent announcements</CardTitle>
        <CardDescription className="text-[13px]">
          Every notice is also recorded in the Audit Log.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2.5 text-[13px]">
        {list.isPending ? (
          <p className="text-muted-foreground text-xs">Loading…</p>
        ) : list.isError ? (
          <p role="alert" className="text-destructive">
            {list.error.message}
          </p>
        ) : list.data.length === 0 ? (
          <p className="text-muted-foreground text-xs">No announcements sent yet.</p>
        ) : (
          list.data.map((a) => (
            <div key={a.id} className="border-b pb-2.5 last:border-b-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <b>{a.kind_text}</b>
                <span className="text-muted-foreground text-xs">
                  {when(a.sent_at)} · {a.audience_label} · by {a.sent_by}
                </span>
              </div>
              <p className="mt-1 whitespace-pre-wrap">{a.text}</p>
              <p className="text-muted-foreground mt-0.5 text-xs">
                Sent to {a.sent}
                {a.not_sent > 0 && `, not sent to ${a.not_sent}`}
              </p>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  );
}
