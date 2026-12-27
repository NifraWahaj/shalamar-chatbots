import type { AccessView } from './api';
import { grouped } from './logic';

/** Every permission under its heading, each ticked if `granted` has it. */
export function PermissionChecks({
  permissions,
  granted,
  onToggle,
}: {
  permissions: AccessView['permissions'];
  granted: readonly string[];
  onToggle: (id: string, on: boolean) => void;
}) {
  return (
    <div className="grid gap-4">
      {grouped(permissions).map(([group, list]) => (
        <fieldset key={group} className="grid gap-0.5">
          <legend className="mb-1 text-sm font-semibold">{group}</legend>
          {list.map((p) => (
            <label
              key={p.id}
              className="hover:bg-muted/60 flex items-start gap-2.5 rounded-md px-2 py-1.5 text-[13px]"
            >
              <input
                type="checkbox"
                className="accent-primary mt-0.5 size-4 shrink-0"
                checked={granted.includes(p.id)}
                onChange={(e) => onToggle(p.id, e.target.checked)}
              />
              <span>
                {p.name}
                <small className="text-muted-foreground block text-xs">{p.description}</small>
              </span>
            </label>
          ))}
        </fieldset>
      ))}
    </div>
  );
}
