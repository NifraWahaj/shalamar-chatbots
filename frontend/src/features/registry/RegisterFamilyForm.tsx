import { XIcon } from 'lucide-react';
import { useRef, useState, type SubmitEventHandler } from 'react';

import { useConfirm } from '@/components/confirm-context';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { today } from '@/lib/format';

import { useRegister, type ChildIn } from './api';
import type { IssuedCodes } from './CodesDialog';
import { RELATIONS } from './logic';
import { RelationSelect } from './RelationSelect';

type ChildRow = ChildIn & { key: number };

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCodes: (codes: IssuedCodes) => void;
  checked: <T>(run: (confirmDuplicate: boolean) => Promise<T>) => Promise<T>;
};

export function RegisterFamilyForm({ open, onOpenChange, onCodes, checked }: Props) {
  const register = useRegister();
  const confirm = useConfirm();
  const keys = useRef(0);
  const key = () => ++keys.current;
  const blankChild = (): ChildRow => ({ key: key(), name: '', dob: '', mr: '' });

  const [phone, setPhone] = useState('');
  const [relation, setRelation] = useState<string>('Mother');
  const [children, setChildren] = useState<ChildRow[]>(() => [blankChild()]);
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const setChild = (k: number, patch: Partial<ChildRow>) =>
    setChildren((rows) => rows.map((r) => (r.key === k ? { ...r, ...patch } : r)));

  const save = async () => {
    setError(null);
    const body = {
      numbers: [{ phone, relation }],
      children: children.map(({ name, dob, mr }) => ({ name, dob, mr })),
      parent_agreed: agreed,
    };
    try {
      const out = await checked((confirm_duplicate) => register.mutateAsync({ ...body, confirm_duplicate }));
      onOpenChange(false);
      onCodes({ title: 'Family registered', out });
      reset();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const reset = () => {
    setPhone('');
    setRelation('Mother');
    setChildren([blankChild()]);
    setAgreed(false);
    setError(null);
  };
  const filled = agreed || phone.trim() !== '' || children.some((c) => c.name || c.dob || c.mr);
  // Closing (Escape, a click outside, the X) never loses a half-filled form without asking.
  const close = (next: boolean) => {
    if (next || !filled) {
      onOpenChange(next);
      return;
    }
    void confirm({
      title: 'Discard this family?',
      description: 'What you have typed will be lost. The family is not registered.',
      confirmLabel: 'Discard',
      cancelLabel: 'Keep editing',
      destructive: true,
    }).then((ok) => {
      if (!ok) return;
      reset();
      onOpenChange(false);
    });
  };

  const submit: SubmitEventHandler = (e) => {
    e.preventDefault();
    void save();
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>Register a family</DialogTitle>
          <DialogDescription>One number per family.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} autoComplete="off">
          {/* Consent before anything is stored. Read out, then ticked. */}
          <section aria-label="Ask the parent first" className="bg-muted mb-3 rounded-lg p-3 text-[13px]">
            <b className="block">Read this to the parent first</b>
            <p className="mt-1">
              Shalamar is testing a WhatsApp chatbot for children. With your permission, we will save your
              child&apos;s name, date of birth and your phone number so the chatbot can be used. Do you agree?
            </p>
            <p className="mt-1 text-right" dir="rtl" lang="ur">
              شالامار بچوں کے لیے ایک واٹس ایپ چیٹ بوٹ جانچ رہا ہے۔ آپ کی اجازت سے ہم آپ کے بچے کا نام، تاریخِ
              پیدائش اور آپ کا فون نمبر محفوظ کریں گے تاکہ چیٹ بوٹ استعمال ہو سکے۔ کیا آپ متفق ہیں؟
            </p>
            <label className="mt-2 flex items-start gap-2 font-medium">
              <input
                type="checkbox"
                checked={agreed}
                onChange={(e) => setAgreed(e.target.checked)}
                className="mt-0.5 size-4"
              />
              The parent agreed
            </label>
          </section>
          <fieldset>
            <legend className="text-sm font-medium">Mobile number</legend>
            <div className="mt-1.5 grid grid-cols-[1fr_120px] gap-1.5">
              <Input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="0300 1234567"
                inputMode="tel"
                aria-label="Mobile number"
              />
              <RelationSelect
                value={relation}
                options={RELATIONS}
                onChange={setRelation}
                label="Who the number belongs to"
              />
            </div>
          </fieldset>

          <fieldset className="mt-2">
            <legend className="sr-only">Children</legend>
            {children.map((c, i) => (
              <div
                key={c.key}
                className="mt-2 grid grid-cols-[minmax(9.5rem,1fr)_minmax(0,1fr)_28px] gap-1.5"
              >
                <Input
                  value={c.name}
                  onChange={(e) => setChild(c.key, { name: e.target.value })}
                  placeholder="Child's name"
                  aria-label={`Child ${i + 1}: name`}
                  className={children.length > 1 ? 'col-span-2' : 'col-span-3'}
                />
                <Input
                  type="date"
                  max={today()}
                  value={c.dob}
                  onChange={(e) => setChild(c.key, { dob: e.target.value })}
                  aria-label={`Child ${i + 1}: date of birth`}
                  className="col-start-1"
                />
                <Input
                  value={c.mr}
                  onChange={(e) => setChild(c.key, { mr: e.target.value })}
                  placeholder="MR (optional)"
                  className="col-span-2"
                  aria-label={`Child ${i + 1}: MR number`}
                />
                {children.length > 1 && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="col-start-3 row-start-1 size-9"
                    aria-label={`Remove child ${i + 1}`}
                    onClick={() => setChildren((rows) => rows.filter((r) => r.key !== c.key))}
                  >
                    <XIcon />
                  </Button>
                )}
              </div>
            ))}
            <Button
              type="button"
              variant="link"
              className="h-auto px-0 py-1.5"
              onClick={() => setChildren((rows) => [...rows, blankChild()])}
            >
              + Add another child
            </Button>
          </fieldset>

          <Button type="submit" className="mt-3 w-full" disabled={register.isPending || !agreed}>
            Register and issue code
          </Button>
          <div role="alert" className="text-destructive mt-2 text-[13px]">
            {error}
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
