import { useState, type SubmitEventHandler } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

import { useRegisterPatient } from './api';
import type { IssuedCodes } from './CodesDialog';

type Props = {
  /** The number, when registering on a family already in the list; otherwise it is typed in. */
  phone?: string;
  onDone: () => void;
  onCodes: (codes: IssuedCodes) => void;
};

/** A diabetes patient, by name and MR number, on the number they will write from. */
export function PatientForm({ phone: fixed, onDone, onCodes }: Props) {
  const register = useRegisterPatient();
  const [phone, setPhone] = useState(fixed ?? '');
  const [name, setName] = useState('');
  const [mr, setMr] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit: SubmitEventHandler<HTMLFormElement> = (e) => {
    e.preventDefault();
    setError(null);
    register.mutate(
      { phone, name, mr, patient_agreed: agreed },
      {
        onSuccess: (out) => {
          onDone();
          if (out.code) onCodes({ title: 'Diabetes patient registered', out });
        },
        onError: (err) => setError(err.message),
      },
    );
  };

  return (
    <form onSubmit={submit} className="grid gap-2 text-[13px]">
      {fixed === undefined && <label htmlFor="patient-phone">Mobile number</label>}
      {fixed === undefined && (
        <Input
          id="patient-phone"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="0300 1234567"
          required
        />
      )}
      <label htmlFor="patient-name">Patient's name</label>
      <Input id="patient-name" value={name} onChange={(e) => setName(e.target.value)} required />
      <label htmlFor="patient-mr">MR number</label>
      <Input id="patient-mr" value={mr} onChange={(e) => setMr(e.target.value)} required />
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
        The patient has agreed to use the chatbot
      </label>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={register.isPending}>
          Register diabetes patient
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
