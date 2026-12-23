import { useState } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import { sortStaff, useChangeStaff, type StaffCatalogue, type StaffMember } from './api';
import { JobTitleSelect } from './JobTitleSelect';
import { jobTitleName } from './options';
import { ResetPasswordDialog } from './ResetPasswordDialog';
import { programmeNames, useProgrammes } from './programmes';
import { RolesDialog } from './RolesDialog';

function StatusBadge({ s }: { s: StaffMember }) {
  if (!s.active) return <Badge className="bg-muted text-muted-foreground">Deactivated</Badge>;
  if (s.locked)
    return (
      <Badge
        className="bg-[#fffaeb] text-[#93540b]"
        title="Too many wrong passwords. Unlocks by itself after 15 minutes, or reset the password."
      >
        Locked
      </Badge>
    );
  return <Badge className="bg-success-bg text-success">Active</Badge>;
}

export function StaffTable({
  staff,
  catalogue,
}: {
  staff: StaffMember[];
  catalogue: StaffCatalogue | undefined;
}) {
  const all = useProgrammes();
  const me = useCurrentUser();
  const change = useChangeStaff();
  const confirm = useConfirm();
  const [resetFor, setResetFor] = useState<StaffMember | null>(null);
  const [rolesFor, setRolesFor] = useState<StaffMember | null>(null);

  const apply = (id: string, body: Parameters<typeof change.mutate>[0]) =>
    change.mutate({ ...body, id }, { onError: (e) => toast.error(e.message) });

  const changeJobTitle = async (s: StaffMember, jobTitle: string) => {
    const ok = await confirm({
      title: `Change ${s.name}'s job title from ${jobTitleName(catalogue, s.job_title)} to ${jobTitleName(catalogue, jobTitle)}?`,
      description: 'Their roles stay as they are.',
      confirmLabel: 'Change job title',
    });
    if (ok) apply(s.id, { id: s.id, job_title: jobTitle });
  };

  const deactivate = async (s: StaffMember) => {
    const ok = await confirm({
      title: `Deactivate ${s.name}?`,
      description: 'They will be signed out straight away. Their name stays in the records.',
      confirmLabel: 'Deactivate',
      destructive: true,
    });
    if (ok) apply(s.id, { id: s.id, active: false });
  };

  return (
    <>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Name</TableHead>
            <TableHead>Job title</TableHead>
            <TableHead>Roles</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Last sign-in</TableHead>
            <TableHead>
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {sortStaff(staff).map((s) => {
            const self = s.id === me.id;
            return (
              <TableRow key={s.id} className={cn(!s.active && 'opacity-60')}>
                <TableCell>
                  <b>{s.name}</b>
                  {self && (
                    <span className="text-primary bg-secondary ml-1 rounded-lg px-[7px] py-px text-[11px] font-semibold">
                      you
                    </span>
                  )}
                  <div className="text-muted-foreground text-xs">{s.username}</div>
                </TableCell>
                <TableCell>
                  <JobTitleSelect
                    catalogue={catalogue}
                    value={s.job_title}
                    onChange={(j) => void changeJobTitle(s, j)}
                    aria-label={`Job title for ${s.name}`}
                    className="h-8 max-w-[190px]"
                  />
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap items-center gap-1">
                    {s.role_titles.map((r) => (
                      <Badge key={r} variant="outline" className="text-[11px]">
                        {r}
                      </Badge>
                    ))}
                    <span className="text-muted-foreground w-full text-[11.5px]">
                      {s.roles.includes('system_admin')
                        ? 'Every programme'
                        : programmeNames(all, s.programmes)}
                    </span>
                    {!self && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-6 px-1.5 text-xs"
                        aria-label={`Change roles and programmes for ${s.name}`}
                        onClick={() => setRolesFor(s)}
                      >
                        Change
                      </Button>
                    )}
                  </div>
                </TableCell>
                <TableCell>
                  <StatusBadge s={s} />
                </TableCell>
                <TableCell className="text-muted-foreground text-xs whitespace-nowrap">
                  {when(s.last_login)}
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap justify-end gap-1.5">
                    <Button size="sm" variant="outline" onClick={() => setResetFor(s)}>
                      Reset password
                    </Button>
                    {!self &&
                      (s.active ? (
                        <Button
                          size="sm"
                          variant="outline"
                          className="text-destructive"
                          onClick={() => void deactivate(s)}
                        >
                          Deactivate
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => apply(s.id, { id: s.id, active: true })}
                        >
                          Reactivate
                        </Button>
                      ))}
                  </div>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <ResetPasswordDialog staff={resetFor} onClose={() => setResetFor(null)} />
      <RolesDialog staff={rolesFor} catalogue={catalogue} onClose={() => setRolesFor(null)} />
    </>
  );
}
