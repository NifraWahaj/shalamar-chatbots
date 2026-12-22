import { PROGRAMME_NAME, type Programme } from './programmes';

/** The programmes a staff member works in: they see only these cases and alerts (administrators
 * see every programme whatever is ticked). */
export function ProgrammeChecks({
  value,
  onChange,
  disabled,
}: {
  value: Programme[];
  onChange: (v: Programme[]) => void;
  disabled?: boolean;
}) {
  return (
    <fieldset className="flex flex-wrap gap-4 text-[13px]" disabled={disabled}>
      <legend className="sr-only">Programmes</legend>
      {(['paediatrics', 'diabetes'] as const).map((p) => (
        <label key={p} className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={value.includes(p)}
            onChange={(e) =>
              onChange(e.target.checked ? [...new Set([...value, p])] : value.filter((x) => x !== p))
            }
          />
          {PROGRAMME_NAME[p]}
        </label>
      ))}
    </fieldset>
  );
}

export type { Programme };
