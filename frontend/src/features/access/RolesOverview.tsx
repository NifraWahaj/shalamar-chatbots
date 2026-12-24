import { CheckIcon } from 'lucide-react';

import { roleColour } from '@/lib/role-colours';
import { cn } from '@/lib/utils';

import { useAccess } from './api';
import { grouped } from './logic';

/** Roles and permissions, Overview: one table, the roles across the top (with how many active
 * accounts hold each), the permissions down the side, a tick where a role has one. */
export function RolesOverview() {
  const access = useAccess();
  if (access.isPending) return <p className="text-muted-foreground text-xs">Loading…</p>;
  if (access.isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        {access.error.message}
      </p>
    );
  const { policy, permissions, held } = access.data;
  const roles = Object.entries(policy.roles);
  return (
    // On a phone the table scrolls sideways: focusable, so the keyboard can scroll it too.
    <div
      role="region"
      aria-labelledby="roles-table-caption"
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="bg-card focus-visible:ring-ring/50 relative overflow-x-auto rounded-lg border shadow-sm outline-none focus-visible:ring-[3px]"
    >
      <table className="w-full border-collapse text-[13px]">
        <caption id="roles-table-caption" className="sr-only">
          What each role can do
        </caption>
        <thead>
          <tr className="border-b">
            <th
              scope="col"
              className="bg-card sticky left-0 min-w-[240px] px-3 py-2.5 text-left font-semibold"
            >
              Permission
            </th>
            {roles.map(([id, r]) => {
              const n = held[id] ?? 0;
              return (
                <th
                  key={id}
                  scope="col"
                  title={r.description}
                  className="min-w-[110px] px-3 py-2.5 text-center align-bottom font-semibold"
                >
                  <span className="flex items-center justify-center gap-1.5">
                    <span aria-hidden className={cn('size-2.5 flex-none rounded-full', roleColour(id).dot)} />
                    {r.title}
                  </span>
                  <span className="text-muted-foreground block text-[11px] font-normal">
                    {n} {n === 1 ? 'account' : 'accounts'}
                  </span>
                </th>
              );
            })}
          </tr>
        </thead>
        {grouped(permissions).map(([group, list]) => (
          <tbody key={group}>
            <tr className="bg-muted/50 border-b">
              <th
                scope="rowgroup"
                colSpan={roles.length + 1}
                className="text-muted-foreground px-3 py-1.5 text-left text-xs font-semibold"
              >
                {group}
              </th>
            </tr>
            {list.map((p) => (
              <tr key={p.id} className="hover:bg-muted/40 border-b">
                <th
                  scope="row"
                  title={p.description}
                  className="bg-card sticky left-0 px-3 py-2 text-left font-normal"
                >
                  {p.name}
                </th>
                {roles.map(([id, r]) => (
                  <td key={id} className="px-3 py-2 text-center">
                    {r.grants.includes(p.id) ? (
                      <CheckIcon aria-label="Yes" className="mx-auto size-4 text-[#2e7d32]" />
                    ) : (
                      <span className="sr-only">No</span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}
