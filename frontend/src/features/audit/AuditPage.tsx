import { ChevronDownIcon, DownloadIcon, SearchIcon, ShieldCheckIcon } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { AppLink } from '@/components/layout/AppLink';
import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useProgrammes } from '@/features/staff/programmes';
import { useCurrentUser } from '@/features/auth/current-user';
import { whenFull } from '@/lib/format';
import { useDebounced } from '@/lib/use-debounced';
import { cn } from '@/lib/utils';

import {
  dayAfter,
  dayStart,
  downloadCsv,
  downloadCaseDataCsv,
  useAudit,
  useAuditSeal,
  type AuditFilters,
} from './api';

// A select item cannot be empty; "everyone" and "all events" are '' everywhere else.
const ALL = '__all__';
const TABS = [
  { id: 'staff', label: 'Staff actions' },
  { id: 'other', label: 'Families and chatbot' },
  { id: '', label: 'All' },
] as const;

/** Whether the log is intact: a small badge when it is; the full warning when it is not. */
function Seal() {
  const seal = useAuditSeal();
  if (!seal.data) {
    return (
      <span role="status" className="text-muted-foreground text-[12.5px]">
        Checking the log…
      </span>
    );
  }
  const s = seal.data;
  if (s.ok) {
    return (
      <span
        role="status"
        title="Each entry is sealed to the one before it, so an entry changed or removed afterwards would show here."
        className="inline-flex items-center gap-1.5 rounded-full bg-[#ecfdf3] px-2.5 py-1 text-[12.5px] font-medium text-[#067647]"
      >
        <ShieldCheckIcon aria-hidden="true" className="size-3.5" />
        Log verified ({s.checked.toLocaleString('en-GB')} entries)
      </span>
    );
  }
  return (
    <p
      role="alert"
      className="bg-danger-bg text-destructive mb-3 rounded-lg px-3 py-2 text-[12.5px] font-semibold"
    >
      {`Warning: entry #${String(s.broken_at)} (${s.at ? whenFull(s.at) : ''}) does not match what was written. The log may have been changed after the fact. Tell an administrator.`}
    </p>
  );
}

/** The Audit Log: administrators, and read-only for the MS, Heads of Department and Director of Nursing. */
export function AuditPage() {
  const me = useCurrentUser();
  const programmes = useProgrammes();
  const [tab, setTab] = useState<AuditFilters['tab']>('staff');
  const [search, setSearch] = useState('');
  const [who, setWho] = useState('');
  const [category, setCategory] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const q = useDebounced(search);
  const filters: AuditFilters = { tab, category, who, q, start: dayStart(from), end: dayAfter(to) };
  const audit = useAudit(filters);
  const data = audit.data;
  const n = data?.entries.length ?? 0;

  return (
    <>
      <PageHeader title="Audit Log" />
      <div className="mx-auto max-w-[1240px] p-5">
        <Tabs value={tab} onValueChange={(v) => setTab(v as AuditFilters['tab'])} className="gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {/* Scrolls in place on a narrow screen rather than widening the page. */}
            <TabsList className="relative max-w-full justify-start overflow-x-auto">
              {TABS.map((t) => (
                <TabsTrigger key={t.id || 'all'} value={t.id}>
                  {t.label}
                  <span className="text-muted-foreground bg-muted ml-1.5 rounded-full px-1.5 text-[11.5px]">
                    {data ? data.counts[t.id || 'all'] : '…'}
                  </span>
                </TabsTrigger>
              ))}
            </TabsList>
            <Seal />
          </div>
          {/* One panel per tab, so each tab names a real panel; only the chosen one has the log. */}
          {TABS.map((t) => (
            <TabsContent key={t.id || 'all'} value={t.id} forceMount>
              {t.id === tab && (
                <>
                  <div className="mb-3 flex flex-wrap items-end gap-2">
                    <div className="relative min-w-[220px] flex-1">
                      <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
                      <Input
                        type="search"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        placeholder="Search a patient, family number (last 4 digits), staff member or detail"
                        aria-label="Search the log"
                        className="pl-8"
                      />
                    </div>
                    <Select value={who || ALL} onValueChange={(v) => setWho(v === ALL ? '' : v)}>
                      <SelectTrigger className="w-[180px]" aria-label="Who">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={ALL}>Everyone</SelectItem>
                        {data?.people.map((p) => (
                          <SelectItem key={p} value={p}>
                            {p}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select value={category || ALL} onValueChange={(v) => setCategory(v === ALL ? '' : v)}>
                      <SelectTrigger className="w-[230px]" aria-label="Kind of event">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={ALL}>All events</SelectItem>
                        {Object.entries(data?.categories ?? {}).map(([id, label]) => (
                          <SelectItem key={id} value={id}>
                            {label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <div className="flex items-center gap-1.5">
                      <Label htmlFor="audit-from" className="text-muted-foreground text-xs font-normal">
                        From
                      </Label>
                      <Input
                        id="audit-from"
                        type="date"
                        value={from}
                        onChange={(e) => setFrom(e.target.value)}
                        className="w-auto"
                      />
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Label htmlFor="audit-to" className="text-muted-foreground text-xs font-normal">
                        To
                      </Label>
                      <Input
                        id="audit-to"
                        type="date"
                        value={to}
                        onChange={(e) => setTo(e.target.value)}
                        className="w-auto"
                      />
                    </div>
                    {/* Read-only for the MS, Heads of Department and Director of Nursing: no export. */}
                    {me.capabilities.manage_staff && (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="outline">
                            <DownloadIcon /> Export <ChevronDownIcon />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem
                            onSelect={() =>
                              downloadCsv(filters).catch((e: unknown) => toast.error((e as Error).message))
                            }
                          >
                            Audit log (CSV)
                          </DropdownMenuItem>
                          {programmes
                            .filter((p) => p.study)
                            .map((p) => (
                              <DropdownMenuItem
                                key={p.id}
                                onSelect={() =>
                                  downloadCaseDataCsv(p.id).catch((e: unknown) =>
                                    toast.error((e as Error).message),
                                  )
                                }
                              >
                                Case data, de-identified{programmes.length > 1 && `: ${p.name}`} (CSV)
                              </DropdownMenuItem>
                            ))}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    )}
                  </div>

                  <p className="text-muted-foreground mb-2 text-[12.5px]" aria-live="polite">
                    {data &&
                      `${n} event${n === 1 ? '' : 's'}${from || to ? ` between ${from || 'the start'} and ${to || 'today'}` : ' (most recent first)'}`}
                  </p>

                  <Card className="gap-0 overflow-hidden py-0">
                    <Table className="table-fixed" label="Audit Log entries">
                      <TableHeader className="bg-muted/50">
                        <TableRow>
                          <TableHead className="w-[150px]">When</TableHead>
                          <TableHead className="w-[160px]">Who</TableHead>
                          <TableHead className="w-[250px]">What</TableHead>
                          <TableHead className="w-[160px]">Patient / family</TableHead>
                          <TableHead>Details</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {audit.isError ? (
                          <TableRow>
                            <TableCell colSpan={5} role="alert" className="text-destructive py-8 text-center">
                              {audit.error.message}
                            </TableCell>
                          </TableRow>
                        ) : !data ? (
                          <TableRow>
                            <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                              Loading…
                            </TableCell>
                          </TableRow>
                        ) : n === 0 ? (
                          <TableRow>
                            <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                              No events match.
                            </TableCell>
                          </TableRow>
                        ) : (
                          data.entries.map((e) => (
                            <TableRow key={e.id} className="align-top">
                              <TableCell className="whitespace-nowrap tabular-nums">
                                {whenFull(e.at)}
                              </TableCell>
                              <TableCell className="whitespace-normal">
                                <b className={cn(e.by === 'staff' && 'text-primary')}>{e.who}</b>
                                {e.by !== 'staff' && (
                                  <small className="text-muted-foreground block text-[11.5px]">
                                    {e.by === 'family' ? 'on WhatsApp' : 'Chatbot'}
                                  </small>
                                )}
                              </TableCell>
                              <TableCell
                                className={cn(
                                  'font-semibold whitespace-normal',
                                  e.severity === 'warn' && 'text-warning',
                                  e.severity === 'bad' && 'text-destructive',
                                )}
                              >
                                {e.label}
                              </TableCell>
                              <TableCell className="whitespace-normal">
                                {e.child &&
                                  (e.case ? (
                                    <AppLink
                                      href={`/admin?id=${encodeURIComponent(e.case)}`}
                                      className="text-primary underline underline-offset-2 hover:no-underline"
                                      title="Open this case"
                                    >
                                      {e.child}
                                    </AppLink>
                                  ) : (
                                    e.child
                                  ))}
                                {e.family && (
                                  <small className="text-muted-foreground block text-[11.5px]">
                                    {e.family}
                                  </small>
                                )}
                              </TableCell>
                              <TableCell className="whitespace-normal break-words">{e.detail}</TableCell>
                            </TableRow>
                          ))
                        )}
                      </TableBody>
                    </Table>
                  </Card>
                </>
              )}
            </TabsContent>
          ))}
        </Tabs>
      </div>
    </>
  );
}
