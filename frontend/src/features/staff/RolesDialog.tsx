import { useState, type SubmitEventHandler } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';

import { useChangeStaff, type StaffCatalogue, type StaffMember } from './api';
import { ProgrammeChecks, type Programme } from './ProgrammeChecks';
import { RoleChecks } from './RoleChecks';

/** Change someone's roles and programmes. Never your own: another administrator does that. */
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
  const [programmes, setProgrammes] = useState<Programme[] | null>(null);
  const areas = programmes ?? staff?.programmes ?? [];

  const close = () => {
    setRoles(null);
    setProgrammes(null);
    change.reset();
    onClose();
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    if (!staff) return;
    change.mutate(
      { id: staff.id, roles: chosen, programmes: areas },
      {
        onSuccess: () => {
          toast.success(`Roles and programmes changed for ${staff.name}.`);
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
            <DialogTitle>Roles and programmes for {staff?.name}</DialogTitle>
          </DialogHeader>
          <RoleChecks catalogue={catalogue} value={chosen} onChange={setRoles} label="Roles" />
          <div className="grid gap-1.5">
            <span className="text-sm font-medium">Programmes</span>
            <ProgrammeChecks value={areas} onChange={setProgrammes} />
            <p className="text-muted-foreground text-xs">
              They see only these programmes' cases and alerts, unless a role gives them every programme.
            </p>
          </div>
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
