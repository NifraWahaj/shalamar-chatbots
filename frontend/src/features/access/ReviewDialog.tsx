import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';

import { useSaveAccess, type AccessPolicy, type AccessPreview, type AccessView } from './api';

/** Before saving: exactly who gains or loses what, anything that stops it, and why (the note). */
export function ReviewDialog({
  open,
  onOpenChange,
  draft,
  preview,
  permissions,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  draft: AccessPolicy;
  preview: AccessPreview | undefined;
  permissions: AccessView['permissions'];
}) {
  const save = useSaveAccess();
  const [note, setNote] = useState('');
  const words = new Map(permissions.map((p) => [p.id, p.description]));
  const blocked = !preview || !preview.valid || preview.problems.length > 0;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Save these changes?</DialogTitle>
          <DialogDescription>
            They apply at once to every account holding these roles, and are recorded in the Audit Log.
          </DialogDescription>
        </DialogHeader>

        {preview?.problems.length ? (
          <div
            role="alert"
            className="border-danger-line bg-danger-bg text-destructive rounded-md border p-3 text-sm"
          >
            <b>This cannot be saved:</b>
            <ul className="mt-1 list-disc pl-5">
              {preview.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <ul aria-label="What changes" className="grid gap-2">
          {preview?.changes.map((c) => (
            <li key={c.role} className="rounded-md border p-3 text-[13px]">
              <b>{c.who}</b>
              {c.status !== 'changed' && <span className="text-muted-foreground"> ({c.status})</span>}
              <span className="text-muted-foreground">
                {' '}
                · {c.accounts} active {c.accounts === 1 ? 'account' : 'accounts'}
              </span>
              {c.gains.length > 0 && (
                <p className="text-success mt-1">
                  Will be able to: {c.gains.map((g) => words.get(g) ?? g).join(' ')}
                </p>
              )}
              {c.loses.length > 0 && (
                <p className="text-destructive mt-1">
                  Will no longer be able to: {c.loses.map((g) => words.get(g) ?? g).join(' ')}
                </p>
              )}
            </li>
          ))}
          {preview && preview.changes.length === 0 && (
            <li className="text-muted-foreground text-sm">
              Titles or ranks only: nobody gains or loses a permission.
            </li>
          )}
        </ul>

        <div className="grid gap-1.5">
          <Label htmlFor="access-note">Reason (required)</Label>
          <Textarea
            id="access-note"
            value={note}
            maxLength={300}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Reason for the change"
          />
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Keep editing
          </Button>
          <Button
            disabled={blocked || !note.trim() || save.isPending}
            onClick={() =>
              save.mutate(
                { policy: draft, note },
                {
                  onSuccess: () => {
                    toast.success('Saved. Changes apply immediately.');
                    setNote('');
                    onOpenChange(false);
                  },
                  onError: (e) => toast.error(e.message),
                },
              )
            }
          >
            Save
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
