import { PlusIcon, SearchIcon } from 'lucide-react';
import { useCallback, useState } from 'react';

import { Button } from '@/components/ui/button';

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { usePageTitle } from '@/lib/use-page-title';
import { cn } from '@/lib/utils';

import { useFamilies } from './api';
import { CodesDialog, type IssuedCodes } from './CodesDialog';
import { FamiliesList } from './FamiliesList';
import { FamilyPanel } from './FamilyPanel';
import { visibleFamilies } from './logic';
import { PatientForm } from './PatientForm';
import { RegisterFamilyForm } from './RegisterFamilyForm';
import { useDuplicateCheck } from './useDuplicateCheck';

/** Patient Registry (staff): register families, give them codes, and keep their records right. */
export function RegistryPage() {
  usePageTitle('Patient Registry');
  const families = useFamilies();
  const [query, setQuery] = useState('');
  const [codes, setCodes] = useState<IssuedCodes | null>(null);
  const [registering, setRegistering] = useState(false);
  const [patient, setPatient] = useState(false);
  // "Show me that family" from a possible duplicate: close the form and find them in the list.
  const [notice, setNotice] = useState<string | null>(null);
  const showFamily = useCallback((search: string, name: string) => {
    setRegistering(false);
    setQuery(search);
    setNotice(`Not registered: showing the family that may already have ${name}.`);
  }, []);
  const checked = useDuplicateCheck(showFamily);

  // The family shown in the panel; none shows the form to register a family.
  const [selected, setSelected] = useState<string | null>(null);
  const family = selected ? families.data?.find((f) => f.phone === selected) : undefined;
  const select = (phone: string) => {
    setSelected(phone);
    // On a narrow screen the panel sits above the list.
    if (window.matchMedia('(max-width: 899px)').matches) window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div
      className={cn(
        'mx-auto grid max-w-[1300px] gap-5 p-5',
        family && 'min-[900px]:grid-cols-[minmax(0,1fr)_minmax(380px,460px)]',
      )}
    >
      <h1 className="sr-only">Patient Registry</h1>
      {/* The family's panel only while one is open; registering is a popup, so the list has the room. */}
      {family && (
        <div className="min-[900px]:order-2">
          <div className="min-[900px]:sticky min-[900px]:top-4">
            <FamilyPanel
              key={family.phone}
              f={family}
              onClose={() => setSelected(null)}
              onCodes={setCodes}
              checked={checked}
            />
          </div>
        </div>
      )}
      <RegisterFamilyForm
        open={registering}
        onOpenChange={setRegistering}
        onCodes={setCodes}
        checked={checked}
      />
      <Card className="min-w-0 gap-0 self-start min-[900px]:order-1">
        <CardHeader className="grid gap-3 pb-3">
          <div className="flex min-h-8 items-center justify-between gap-3">
            <CardTitle className="text-[15px]">Registered families</CardTitle>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" onClick={() => setPatient(true)}>
                <PlusIcon /> Register a diabetes patient
              </Button>
              <Button size="sm" onClick={() => setRegistering(true)}>
                <PlusIcon /> Register a family
              </Button>
            </div>
          </div>
          {notice && (
            <p role="status" className="text-[13px] text-amber-800">
              {notice}
            </p>
          )}
          <div className="relative">
            <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
            <Input
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setNotice(null);
              }}
              placeholder="Search number, name or MR"
              aria-label="Search families"
              autoComplete="off"
              className="pl-8"
            />
          </div>
        </CardHeader>
        <CardContent>
          {families.isPending ? (
            <p className="text-muted-foreground text-xs">Loading…</p>
          ) : families.isError ? (
            <p role="alert" className="text-destructive text-sm">
              {families.error.message}
            </p>
          ) : (
            <FamiliesList
              families={visibleFamilies(families.data, query)}
              selected={selected}
              onSelect={select}
            />
          )}
        </CardContent>
      </Card>
      <Dialog open={patient} onOpenChange={setPatient}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Register a diabetes patient</DialogTitle>
            <DialogDescription>
              On the number they will write from. A number new to the chatbot gets a one-time code for the
              patient; a number that already uses it does not need one.
            </DialogDescription>
          </DialogHeader>
          <PatientForm onDone={() => setPatient(false)} onCodes={setCodes} />
        </DialogContent>
      </Dialog>
      <CodesDialog
        issued={codes}
        onDone={() => setCodes(null)}
        onAnother={
          codes?.title === 'Family registered'
            ? () => {
                setCodes(null);
                setRegistering(true);
              }
            : undefined
        }
      />
    </div>
  );
}
