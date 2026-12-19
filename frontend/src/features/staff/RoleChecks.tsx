import type { StaffCatalogue } from './api';

/** One tick per role: a person can hold more than one. */
export function RoleChecks({
  catalogue,
  value,
  onChange,
  label,
}: {
  catalogue: StaffCatalogue | undefined;
  value: string[];
  onChange: (roles: string[]) => void;
  label: string;
}) {
  return (
    <fieldset className="grid gap-1.5" aria-label={label}>
      {catalogue?.roles.map((r) => (
        <label key={r.id} className="flex items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            className="accent-primary size-4"
            checked={value.includes(r.id)}
            onChange={(e) => onChange(e.target.checked ? [...value, r.id] : value.filter((x) => x !== r.id))}
          />
          {r.title}
        </label>
      ))}
    </fieldset>
  );
}
