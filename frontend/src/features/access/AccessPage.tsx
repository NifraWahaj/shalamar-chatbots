import { PlusIcon } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useDebounced } from '@/lib/use-debounced';
import { whenFull } from '@/lib/format';
import { cn } from '@/lib/utils';

import { useAccess, usePreview, useResetAccess, type AccessPolicy, type AccessView } from './api';
import { HistoryDialog } from './HistoryDialog';
import { AddRoleDialog } from './AddRoleDialog';
import { addRole, roleId, toggleGrant } from './logic';
import { ReviewDialog } from './ReviewDialog';
import { RolesOverview } from './RolesOverview';

/** Roles and permissions (administrators): who can do what, changed here and saved in versions. */
export function AccessPage() {
  const access = useAccess();
  // Kept here, outside the draft: what you were looking at stays selected after a save.
  const [selected, setSelected] = useState('doctor');
  return (
    <>
      <PageHeader title="Roles and permissions" />
      <Tabs defaultValue="overview" className="mx-auto max-w-[1300px] gap-0 px-5 pt-4">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="change">Change permissions</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" className="py-4">
          <RolesOverview />
        </TabsContent>
        <TabsContent value="change">
          {access.isPending ? (
            <p className="text-muted-foreground p-6 text-xs">Loading…</p>
          ) : access.isError ? (
            <p role="alert" className="text-destructive p-6 text-sm">
              {access.error.message}
            </p>
          ) : (
            // Keyed by version: a save (here or elsewhere) starts a fresh draft from what was saved.
            <Editor
              key={access.data.version}
              view={access.data}
              selected={selected}
              setSelected={setSelected}
            />
          )}
        </TabsContent>
      </Tabs>
    </>
  );
}

function Editor({
  view,
  selected,
  setSelected,
}: {
  view: AccessView;
  selected: string;
  setSelected: (s: string) => void;
}) {
  const [draft, setDraft] = useState<AccessPolicy>(view.policy);
  const [reviewing, setReviewing] = useState(false);
  const [history, setHistory] = useState(false);
  const [adding, setAdding] = useState(false);
  const reset = useResetAccess();
  const confirm = useConfirm();

  const dirty = JSON.stringify(draft) !== JSON.stringify(view.policy);
  const preview = usePreview(useDebounced(dirty ? draft : null, 300));
  const role = draft.roles[selected] ? selected : (Object.keys(draft.roles)[0] ?? '');

  const resetToAgreed = async () => {
    const ok = await confirm({
      title: 'Restore the default configuration?',
      description:
        'Every role returns to its default permissions. Saved as a new version and recorded in the Audit Log.',
      confirmLabel: 'Restore default',
      destructive: true,
    });
    if (ok) {
      reset.mutate('', {
        onSuccess: () => toast.success('Default configuration restored.'),
        onError: (e) => toast.error(e.message),
      });
    }
  };

  return (
    <div className="mx-auto grid max-w-[1360px] gap-5 p-5 pb-24">
      <div className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-2 text-[12.5px]">
        <span>
          {view.source === 'agreed'
            ? 'Current version: default configuration.'
            : `Current version: ${view.version}, saved by ${view.changed_by} on ${view.changed_at ? whenFull(view.changed_at) : ''}.`}
        </span>
        <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => setHistory(true)}>
          History
        </Button>
        {view.source === 'saved' && (
          <Button
            size="sm"
            variant="outline"
            className="h-7 text-xs"
            disabled={reset.isPending || dirty}
            onClick={() => void resetToAgreed()}
          >
            Restore default
          </Button>
        )}
      </div>

      <div className="grid gap-5 min-[900px]:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="gap-0 self-start py-3">
          <CardContent className="px-3">
            <nav aria-label="Roles">
              <ul>
                {Object.entries(draft.roles).map(([id, r]) => (
                  <li key={id}>
                    <button
                      type="button"
                      aria-current={id === role ? 'true' : undefined}
                      onClick={() => setSelected(id)}
                      className={cn(
                        'hover:bg-muted flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-[13px]',
                        id === role && 'bg-secondary text-primary font-semibold',
                      )}
                    >
                      <span>{r.title}</span>
                      <span className="text-muted-foreground text-[11px]">{view.held[id] ?? 0}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
            <Button
              size="sm"
              variant="outline"
              className="mt-2 h-7 w-full text-xs"
              onClick={() => setAdding(true)}
            >
              <PlusIcon aria-hidden />
              Add a role
            </Button>
          </CardContent>
        </Card>
        <Permissions
          policy={draft}
          role={role}
          holders={view.held[role] ?? 0}
          permissions={view.permissions}
          onChange={setDraft}
        />
      </div>

      {dirty && (
        <div
          role="region"
          aria-label="Unsaved changes"
          className="bg-card fixed inset-x-0 bottom-0 z-30 flex items-center justify-center gap-3 border-t px-5 py-3 shadow-lg"
        >
          <span className="text-sm">
            {preview.data?.changes.length ?? 0} {preview.data?.changes.length === 1 ? 'change' : 'changes'}{' '}
            not saved yet.
          </span>
          <Button variant="outline" onClick={() => setDraft(view.policy)}>
            Discard
          </Button>
          <Button onClick={() => setReviewing(true)}>Review and save</Button>
        </div>
      )}

      <ReviewDialog
        open={reviewing}
        onOpenChange={setReviewing}
        draft={draft}
        preview={preview.data}
        permissions={view.permissions}
      />
      <HistoryDialog open={history} onOpenChange={setHistory} />
      <AddRoleDialog
        open={adding}
        onOpenChange={setAdding}
        permissions={view.permissions}
        taken={Object.values(draft.roles).map((r) => r.title)}
        onAdd={(r) => {
          const id = roleId(draft, r.title);
          setDraft(addRole(draft, id, r));
          setSelected(id);
        }}
      />
    </div>
  );
}

function Permissions({
  policy,
  role,
  holders,
  permissions,
  onChange,
}: {
  policy: AccessPolicy;
  role: string;
  holders: number;
  permissions: AccessView['permissions'];
  onChange: (p: AccessPolicy) => void;
}) {
  const r = policy.roles[role];
  const own = new Set(r?.grants ?? []);
  return (
    <Card className="min-w-0 gap-3">
      <CardHeader>
        <CardTitle className="text-[15px]">{r?.title}</CardTitle>
        <CardDescription className="text-[12.5px]">
          {holders
            ? `${holders} active ${holders === 1 ? 'account holds' : 'accounts hold'} this role.`
            : 'No active account holds this role.'}
        </CardDescription>
      </CardHeader>
      <CardContent>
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
                checked={own.has(p.id)}
                onChange={(e) => onChange(toggleGrant(policy, role, p.id, e.target.checked))}
              />
              <span>{p.description}</span>
            </label>
          ))}
        </fieldset>
      </CardContent>
    </Card>
  );
}
