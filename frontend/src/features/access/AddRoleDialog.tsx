import { useState } from 'react';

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

import type { AccessView } from './api';

/** A new role: its name, one line on who it is for, and what it can do. Added to the draft only:
 * it is saved, like any change, after the review and a reason. */
export function AddRoleDialog({
  open,
  onOpenChange,
  permissions,
  taken,
  onAdd,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  permissions: AccessView['permissions'];
  taken: string[];
  onAdd: (role: { title: string; description: string; grants: string[] }) => void;
}) {
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [grants, setGrants] = useState<string[]>([]);
  const name = title.trim();
  const clash = taken.some((t) => t.toLowerCase() === name.toLowerCase());

  const close = (o: boolean) => {
    if (!o) {
      setTitle('');
      setDescription('');
      setGrants([]);
    }
    onOpenChange(o);
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Add a role</DialogTitle>
          <DialogDescription>
            Nothing changes until you review and save. Give it to accounts on Staff Accounts afterwards.
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!name || clash) return;
            onAdd({
              title: name,
              description: description.trim(),
              grants: permissions.map((p) => p.id).filter((id) => grants.includes(id)),
            });
            close(false);
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor="role-title">Name</Label>
            <Input
              id="role-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={60}
              aria-invalid={clash || undefined}
              aria-describedby={clash ? 'role-title-clash' : undefined}
              required
            />
            {clash && (
              <p id="role-title-clash" className="text-destructive text-xs">
                There is already a role with this name.
              </p>
            )}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="role-description">Who it is for</Label>
            <Input
              id="role-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={200}
            />
          </div>
          <fieldset className="grid gap-0.5">
            <legend className="mb-1 text-sm font-semibold">Permissions</legend>
            {permissions.map((p) => (
              <label
                key={p.id}
                className="hover:bg-muted/60 flex items-start gap-2.5 rounded-md px-2 py-1.5 text-[13px]"
              >
                <input
                  type="checkbox"
                  className="accent-primary mt-0.5 size-4 shrink-0"
                  checked={grants.includes(p.id)}
                  onChange={(e) =>
                    setGrants(e.target.checked ? [...grants, p.id] : grants.filter((g) => g !== p.id))
                  }
                />
                <span>{p.description}</span>
              </label>
            ))}
          </fieldset>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => close(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!name || clash}>
              Add role
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
