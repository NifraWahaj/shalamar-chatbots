import { PlusIcon, SearchIcon } from 'lucide-react';
import { useCallback, useDeferredValue, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { usePageTitle } from '@/lib/use-page-title';
import { cn } from '@/lib/utils';

import { useFind, useForms } from './api';
import { CodesDialog } from './CodesDialog';
import type { IssuedCodes } from './codes';
import { NumberPanel } from './NumberPanel';
import { NumbersList } from './NumbersList';
import { RegisterForm } from './RegisterForm';
import { useDuplicateCheck } from './useDuplicateCheck';

/** As few letters or digits as the server searches by (src/shalamar/registering.py, SHORTEST). */
const SHORTEST = 3;

/** Patient Registry (staff): register people for the chatbots, give their codes, keep their records right. */
export function RegistryPage() {
  usePageTitle('Patient Registry');
  const [query, setQuery] = useState('');
  const typed = useDeferredValue(query.trim());
  const words = typed.length < SHORTEST ? '' : typed;
  const found = useFind(words);
  const forms = useForms();
  const [codes, setCodes] = useState<IssuedCodes | null>(null);
  const [registering, setRegistering] = useState(false);
  // The number shown in the panel beside the list, if any.
  const [selected, setSelected] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const select = useCallback((phone: string) => {
    setRegistering(false);
    setNotice(null);
    setSelected(phone);
    // On a narrow screen the panel sits above the list.
    if (window.matchMedia('(max-width: 899px)').matches) window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);
  // "Show me that family" from a possible duplicate: close the form and open them.
  const showFamily = useCallback(
    (phone: string, name: string) => {
      select(phone);
      setNotice(`Not registered: showing the family that may already have ${name}.`);
    },
    [select],
  );
  const checked = useDuplicateCheck(showFamily);

  return (
    <div
      className={cn(
        'mx-auto grid max-w-[1300px] gap-5 p-5',
        selected && 'min-[900px]:grid-cols-[minmax(0,1fr)_minmax(380px,460px)]',
      )}
    >
      <h1 className="sr-only">Patient Registry</h1>
      {/* The number's panel only while one is open; registering is a popup, so the list has the room. */}
      {selected && (
        <div className="min-[900px]:order-2">
          <div className="min-[900px]:sticky min-[900px]:top-4">
            <NumberPanel
              key={selected}
              phone={selected}
              onClose={() => setSelected(null)}
              onCodes={setCodes}
              onChanged={setSelected}
              checked={checked}
            />
          </div>
        </div>
      )}
      {registering && forms.data && (
        <RegisterForm
          forms={forms.data}
          onClose={() => setRegistering(false)}
          onCodes={setCodes}
          onOpenNumber={select}
          checked={checked}
        />
      )}
      <Card className="min-w-0 gap-0 self-start min-[900px]:order-1">
        <CardHeader className="grid gap-3 pb-3">
          <div className="flex min-h-8 items-center justify-between gap-3">
            <CardTitle className="text-[15px]">Registered families</CardTitle>
            <Button size="sm" disabled={!forms.data?.length} onClick={() => setRegistering(true)}>
              <PlusIcon /> Register a family
            </Button>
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
              placeholder="Search by number, name or MR"
              aria-label="Search families"
              autoComplete="off"
              className="pl-8"
            />
          </div>
        </CardHeader>
        <CardContent>
          {found.data && (
            <p className="mb-2 text-[13px]">
              {found.data.total === 1 ? '1 number registered.' : `${found.data.total} numbers registered.`}{' '}
              Search by number, name or MR to find one.
            </p>
          )}
          <p className="text-muted-foreground mb-1 text-xs font-medium">
            {words ? 'Matching your search' : 'Needs action or registered today'}
          </p>
          {found.isPending ? (
            <p className="text-muted-foreground text-xs">Loading…</p>
          ) : found.isError ? (
            <p role="alert" className="text-destructive text-sm">
              {found.error.message}
            </p>
          ) : found.data.numbers.length ? (
            <NumbersList numbers={found.data.numbers} selected={selected} onSelect={select} />
          ) : (
            <p className="text-muted-foreground py-3 text-xs">
              {words ? 'No families match.' : 'Nothing needs action today.'}
            </p>
          )}
          {found.data?.more && (
            <p className="text-muted-foreground mt-2 text-xs">
              More families match. Refine the search to find the right one.
            </p>
          )}
        </CardContent>
      </Card>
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
