import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

import { useChangeNumber } from './api';
import { fmtPhone } from './logic';

/**
 * Correct a wrong digit in a family's number.
 *
 * A family has one number, so a wrong digit is not an inconvenience: every code goes to a
 * stranger and the real family cannot be reached at all. Until this went in the only remedy
 * was to remove the family and register them again, losing their people and their history.
 */
export function NumberForm({
  phone,
  onDone,
  onChanged,
}: {
  phone: string;
  onDone: () => void;
  onChanged: (phone: string) => void;
}) {
  const change = useChangeNumber();
  const confirm = useConfirm();
  const [next, setNext] = useState('');
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setError(null);
    const ok = await confirm({
      title: `Change ${fmtPhone(phone)} to ${next.trim()}?`,
      description:
        'Everyone registered on it, their records and the conversation move to the new number. The previous number loses access, and every code sent to it must be issued again. A backup is kept, and the change is recorded in the Audit Log.',
      confirmLabel: 'Change number',
      destructive: true,
    });
    if (!ok) return;
    try {
      const out = await change.mutateAsync({ phone, new_phone: next });
      toast.success(
        `Now ${fmtPhone(out.phone)}. Issue every code again: earlier codes went to the previous number.`,
      );
      onDone();
      onChanged(out.phone);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void save();
  };

  return (
    <form onSubmit={submit}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-muted-foreground text-sm">
          Current number: <b className="text-foreground">{fmtPhone(phone)}</b>. Corrected number:
        </span>
        <Input
          value={next}
          onChange={(e) => setNext(e.target.value)}
          placeholder="0300 1234567"
          aria-label="The corrected mobile number"
          className="w-44"
        />
        <Button type="submit" size="sm" className="h-9" disabled={change.isPending || !next.trim()}>
          Save
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-9" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <p role="alert" className="text-destructive mt-1 text-[13px] empty:hidden">
        {error}
      </p>
    </form>
  );
}
