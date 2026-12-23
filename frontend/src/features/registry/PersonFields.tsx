import { Input } from '@/components/ui/input';
import { today } from '@/lib/format';

import type { RegisterField } from './api';
import { inSentence } from './logic';
import { ChoiceSelect } from './ChoiceSelect';

/** The details a chatbot asks for about one person, drawn from what it declares. */
export function PersonFields({
  fields,
  values,
  onChange,
  who,
  disabled,
}: {
  fields: RegisterField[];
  values: Record<string, string>;
  onChange: (values: Record<string, string>) => void;
  /** "Child 1": names each box for a screen reader, when there are several people. */
  who?: string;
  disabled?: boolean;
}) {
  return (
    <div className="grid grid-cols-2 gap-1.5">
      {fields.map((f) => {
        const label = who ? `${who}: ${inSentence(f.label)}` : f.label;
        const set = (v: string) => onChange({ ...values, [f.id]: v });
        return (
          <div
            key={f.id}
            className={f.id === 'name' ? 'col-span-2 grid gap-0.5' : 'grid content-start gap-0.5'}
          >
            <span className="text-muted-foreground text-xs" aria-hidden>
              {f.label}
              {!f.required && ' (optional)'}
            </span>
            {f.kind === 'choice' ? (
              <ChoiceSelect
                value={values[f.id] ?? ''}
                options={f.options}
                onChange={set}
                label={label}
                disabled={disabled}
              />
            ) : (
              <Input
                type={f.kind === 'date' ? 'date' : 'text'}
                max={f.kind === 'date' ? today() : undefined}
                value={values[f.id] ?? ''}
                onChange={(e) => set(e.target.value)}
                aria-label={label}
                disabled={disabled}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
