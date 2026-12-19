import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

import { useChangeStaff, type StaffMember } from './api';

/** A new password for someone; they are signed out everywhere. */
export function ResetPasswordDialog({ staff, onClose }: { staff: StaffMember | null; onClose: () => void }) {
  const change = useChangeStaff();
  const [password, setPassword] = useState('');

  const close = () => {
    setPassword('');
    change.reset();
    onClose();
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!staff || !password) return;
    change.mutate(
      { id: staff.id, password },
      {
        onSuccess: () => {
          toast.success(`New password set for ${staff.name}.`);
          close();
        },
      },
    );
  };

  return (
    <Dialog open={staff !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Reset password{staff && ` for ${staff.name}`}</DialogTitle>
            <DialogDescription>At least 10 characters. They will be signed out everywhere.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-1.5">
            <Label htmlFor="new-password">New password</Label>
            <Input
              id="new-password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-invalid={change.isError}
              aria-describedby={change.isError ? 'new-password-error' : undefined}
            />
            {change.isError && (
              <p id="new-password-error" role="alert" className="text-destructive text-[13px]">
                {change.error.message}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={!password || change.isPending}>
              Set password
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
