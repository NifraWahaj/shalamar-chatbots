import { toast } from 'sonner';

import { useProgrammes, type Programme } from '@/features/staff/programmes';

import { useSetProgrammes, type Family } from './api';

/** Which chatbots this number may use. */
export function ProgrammesSection({ f }: { f: Family }) {
  const setProgrammes = useSetProgrammes();
  const all = useProgrammes();

  const toggle = (programme: Programme, on: boolean) => {
    const next = on
      ? [...new Set([...f.programmes, programme])]
      : f.programmes.filter((p) => p !== programme);
    setProgrammes.mutate({ phone: f.phone, programmes: next }, { onError: (e) => toast.error(e.message) });
  };

  return (
    <section aria-labelledby="family-programmes" className="grid gap-1.5 border-t pt-3 text-[13px]">
      <h3 id="family-programmes" className="text-muted-foreground text-xs font-bold tracking-wide uppercase">
        Programmes
      </h3>
      <div className="flex flex-wrap gap-4">
        {all.map(({ id: p, name }) => (
          <label key={p} className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={f.programmes.includes(p)}
              disabled={setProgrammes.isPending}
              onChange={(e) => toggle(p, e.target.checked)}
            />
            {name}
          </label>
        ))}
      </div>
    </section>
  );
}
