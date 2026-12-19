import { useState, type SubmitEventHandler } from 'react';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';

type Props = {
  open: boolean;
  title: string;
  description: string;
  label: string;
  confirmLabel: string;
  onConfirm: (note: string) => void;
  onClose: () => void;
};

/** An action with an optional note: escalating a case, marking it reviewed. */
export function NoteDialog({ open, title, description, label, confirmLabel, onConfirm, onClose }: Props) {
  const [note, setNote] = useState('');
  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    onConfirm(note);
    setNote('');
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{description}</DialogDescription>
          </DialogHeader>
          <div className="grid gap-1.5">
            <Label htmlFor="case-note">{label}</Label>
            <Textarea id="case-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit">{confirmLabel}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
