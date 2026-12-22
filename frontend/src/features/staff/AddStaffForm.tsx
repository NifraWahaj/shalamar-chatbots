import { useState, type SubmitEventHandler } from 'react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { roleColour } from '@/lib/role-colours';
import { cn } from '@/lib/utils';

import { useCreateStaff, type StaffCatalogue } from './api';
import { JobTitleSelect } from './JobTitleSelect';
import { ProgrammeChecks, type Programme } from './ProgrammeChecks';
import { RoleChecks } from './RoleChecks';

const EMPTY = { name: '', username: '', password: '' };

export function AddStaffForm({ catalogue }: { catalogue: StaffCatalogue | undefined }) {
  const create = useCreateStaff();
  const [fields, setFields] = useState(EMPTY);
  const [jobTitle, setJobTitle] = useState('');
  const [roles, setRoles] = useState<string[]>([]);
  // None ticked to start: each account is given its programmes (one at least).
  const [programmes, setProgrammes] = useState<Programme[]>([]);
  const [adjusting, setAdjusting] = useState(false);
  const [added, setAdded] = useState<string | null>(null);

  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) =>
    setFields((f) => ({ ...f, [k]: e.target.value }));

  // A job title brings its roles; they are adjusted only for an exception.
  const changeJobTitle = (id: string) => {
    setJobTitle(id);
    setAdjusting(false);
    setRoles(catalogue?.job_titles.find((j) => j.id === id)?.roles ?? []);
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    setAdded(null);
    create.mutate(
      { ...fields, roles, job_title: jobTitle, programmes },
      {
        onSuccess: (staff) => {
          setAdded(`Added ${staff.name}.`);
          setFields(EMPTY);
          setJobTitle('');
          setRoles([]);
          setProgrammes([]);
          setAdjusting(false);
        },
      },
    );
  };

  return (
    <Card className="gap-0 self-start">
      <CardHeader className="pb-3">
        <CardTitle className="text-[15px]">Add a staff member</CardTitle>
        <CardDescription className="text-[12.5px]">
          Share the username and password with the staff member in person.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-1.5" autoComplete="off">
          <Label htmlFor="staff-name" className="mt-1">
            Full name
          </Label>
          <Input
            id="staff-name"
            value={fields.name}
            onChange={set('name')}
            placeholder="As it should appear in the records"
          />

          <Label htmlFor="staff-username" className="mt-2.5">
            Username
          </Label>
          <Input
            id="staff-username"
            value={fields.username}
            onChange={set('username')}
            placeholder="e.g. firstname.lastname"
          />

          <Label htmlFor="staff-job" className="mt-2.5">
            Job title
          </Label>
          <JobTitleSelect id="staff-job" catalogue={catalogue} value={jobTitle} onChange={changeJobTitle} />

          <div className="mt-2.5 flex items-center justify-between">
            <span className="text-sm leading-none font-medium">Roles</span>
            {jobTitle && (
              <button
                type="button"
                className="text-primary text-xs underline underline-offset-2 hover:no-underline"
                onClick={() => setAdjusting((a) => !a)}
              >
                {adjusting ? 'Done' : 'Adjust roles'}
              </button>
            )}
          </div>
          {jobTitle && !adjusting ? (
            <div className="flex flex-wrap gap-1" aria-label="Roles from the job title">
              {roles.map((r) => (
                <span
                  key={r}
                  className={cn('rounded px-1.5 py-0.5 text-[11px] font-medium', roleColour(r).chip)}
                >
                  {catalogue?.roles.find((x) => x.id === r)?.title ?? r}
                </span>
              ))}
            </div>
          ) : (
            <RoleChecks catalogue={catalogue} value={roles} onChange={setRoles} label="Roles" />
          )}

          <span className="mt-2.5 text-sm leading-none font-medium">Programmes</span>
          <ProgrammeChecks value={programmes} onChange={setProgrammes} />

          <Label htmlFor="staff-password" className="mt-2.5">
            Password
          </Label>
          <Input
            id="staff-password"
            type="password"
            autoComplete="new-password"
            value={fields.password}
            onChange={set('password')}
            placeholder="At least 10 characters"
          />

          <Button type="submit" className="mt-3.5 justify-self-start" disabled={create.isPending}>
            Add staff member
          </Button>
          <div role="status" className="mt-2 text-[13px]">
            {create.isError ? (
              <span className="text-destructive">{create.error.message}</span>
            ) : (
              added && <span className="text-success">{added}</span>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
