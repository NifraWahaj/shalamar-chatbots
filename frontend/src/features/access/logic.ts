import type { AccessPolicy, AccessView } from './api';

type Permissions = AccessView['permissions'];

/** The permissions under their headings, both in the server's order. */
export function grouped(permissions: Permissions): [string, Permissions][] {
  const groups = new Map<string, Permissions>();
  for (const p of permissions) groups.set(p.group, [...(groups.get(p.group) ?? []), p]);
  return [...groups];
}

/** The same policy with one role's permission switched on or off. */
export function toggleGrant(
  policy: AccessPolicy,
  role: string,
  permission: string,
  on: boolean,
): AccessPolicy {
  const next: AccessPolicy = structuredClone(policy);
  const r = next.roles[role];
  if (r) r.grants = on ? [...new Set([...r.grants, permission])] : r.grants.filter((g) => g !== permission);
  return next;
}

/** A role's id from its name: "Nurse lead" → nurse_lead, made unique among the roles there are. */
export function roleId(policy: AccessPolicy, title: string): string {
  const base =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^[^a-z]+|_+$/g, '') || 'role';
  let id = base;
  for (let n = 2; policy.roles[id]; n++) id = `${base}_${n}`;
  return id;
}

/** The same policy with a new role. */
export function addRole(
  policy: AccessPolicy,
  id: string,
  role: { title: string; description: string; grants: string[] },
): AccessPolicy {
  const next: AccessPolicy = structuredClone(policy);
  next.roles[id] = role;
  return next;
}
