import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';

import { useNewPatientCode, useSetProgrammes, type Family } from './api';
import type { IssuedCodes } from './CodesDialog';
import { PatientForm } from './PatientForm';

const NAME: Record<string, string> = { paediatrics: "Child's illness", diabetes: 'Diabetes' };

/**
 * Which chatbots this number may pick from the shared menu, and its diabetes patient (registered
 * at the desk by name and MR number, with their own one-time code if the number is new).
 */
export function ProgrammesSection({ f, onCodes }: { f: Family; onCodes: (codes: IssuedCodes) => void }) {
  const setProgrammes = useSetProgrammes();
  const newCode = useNewPatientCode();
  const [adding, setAdding] = useState(false);
  const patient = f.patients.find((p) => p.programme === 'diabetes');

  const toggle = (programme: 'paediatrics' | 'diabetes', on: boolean) => {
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
        {(['paediatrics', 'diabetes'] as const).map((p) => (
          <label key={p} className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={f.programmes.includes(p)}
              disabled={setProgrammes.isPending || (p === 'diabetes' && !patient)}
              onChange={(e) => toggle(p, e.target.checked)}
            />
            {NAME[p]}
          </label>
        ))}
      </div>
      {patient ? (
        <div className="flex flex-wrap items-center gap-2">
          <span>
            Diabetes patient: <b>{patient.name}</b> · {patient.mr} ·{' '}
            <span className="text-muted-foreground">{patient.code_state_text}</span>
          </span>
          {patient.code_state !== 'active' && (
            <Button
              size="sm"
              variant="outline"
              className="h-7"
              disabled={newCode.isPending}
              onClick={() =>
                newCode.mutate(
                  { phone: f.phone },
                  {
                    onSuccess: (out) => onCodes({ title: 'New code for the diabetes patient', out }),
                    onError: (e) => toast.error(e.message),
                  },
                )
              }
            >
              New code
            </Button>
          )}
        </div>
      ) : adding ? (
        <PatientForm phone={f.phone} onDone={() => setAdding(false)} onCodes={onCodes} />
      ) : (
        <Button
          size="sm"
          variant="outline"
          className="h-7 justify-self-start"
          onClick={() => setAdding(true)}
        >
          Register a diabetes patient on this number
        </Button>
      )}
    </section>
  );
}
