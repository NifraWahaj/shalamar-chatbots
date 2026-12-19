import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';

import { useChangeStaff, type StaffCatalogue, type StaffMember } from './api';
import { RoleChecks } from './RoleChecks';

/** Change someone's roles. Never your own: another administrator does that. */
export function RolesDialog({
  staff,
  catalogue,
  onClose,
}: {
  staff: StaffMember | null;
  catalogue: StaffCatalogue | undefined;
  onClose: () => void;
}) {
  const change = useChangeStaff();
  const [roles, setRoles] = useState<string[] | null>(null);
  const chosen = roles ?? staff?.roles ?? [];

  const close = () => {
    setRoles(null);
    change.reset();
    onClose();
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!staff) return;
    change.mutate(
      { id: staff.id, roles: chosen },
      {
        onSuccess: () => {
          toast.success(`Roles changed for ${staff.name}.`);
          close();
        },
      },
    );
  };

  return (
    <Dialog open={staff !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent className="sm:max-w-sm">
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Roles for {staff?.name}</DialogTitle>
          </DialogHeader>
          <RoleChecks catalogue={catalogue} value={chosen} onChange={setRoles} label="Roles" />
          {change.isError && (
            <p role="alert" className="text-destructive text-[13px]">
              {change.error.message}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={change.isPending || chosen.length === 0}>
              Save roles
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
