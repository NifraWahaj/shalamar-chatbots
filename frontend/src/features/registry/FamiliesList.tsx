import { cn } from '@/lib/utils';

import type { Family } from './api';
import { fmtPhone, needsAction, registeredOn } from './logic';

/** The slim list: one line per family. Choosing one shows it in the panel beside the list. */
export function FamiliesList({
  families,
  selected,
  onSelect,
}: {
  families: Family[];
  selected: string | null;
  onSelect: (phone: string) => void;
}) {
  if (!families.length) return <p className="text-muted-foreground py-3 text-xs">No families match.</p>;
  return (
    <ul aria-label="Registered families" className="divide-y">
      {families.map((f) => {
        const flag = needsAction(f);
        const on = selected === f.phone;
        return (
          <li key={f.phone}>
            <button
              type="button"
              aria-current={on ? 'true' : undefined}
              onClick={() => onSelect(f.phone)}
              className={cn(
                'focus-visible:ring-ring/50 grid w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-0.5 rounded-md px-2 py-2 text-left outline-none hover:bg-[#F0F7F3] focus-visible:ring-[3px]',
                on && 'bg-[#E0F0E8] hover:bg-[#E0F0E8]',
              )}
            >
              <span className="flex min-w-0 items-center gap-1.5">
                <b className="whitespace-nowrap">{fmtPhone(f.phone)}</b>
                {f.numbers[0]?.relation && (
                  <span className="text-muted-foreground text-xs">{f.numbers[0].relation}</span>
                )}
              </span>
              <span className="text-muted-foreground text-xs whitespace-nowrap">{registeredOn(f)}</span>
              <span className="text-muted-foreground min-w-0 truncate text-[13px]">
                {[...f.children.map((c) => c.name), ...f.patients.map((p) => `${p.name} (diabetes)`)].join(
                  ', ',
                )}
              </span>
              <span>
                {flag && (
                  <span
                    className={cn(
                      'rounded-full px-2 py-0.5 text-[11.5px] whitespace-nowrap',
                      flag.tone === 'warn' ? 'bg-warning-bg text-warning' : 'bg-secondary text-primary',
                    )}
                  >
                    {flag.text}
                  </span>
                )}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
