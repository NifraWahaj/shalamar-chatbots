import { ChevronDownIcon, ChevronRightIcon, SearchIcon } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { useCurrentUser } from '@/features/auth/current-user';
import { programmeName, useProgrammes } from '@/features/staff/programmes';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import type { CaseSummary } from './api';
import { groupByFamily, matches, recentEmergency, sortCases, tagOf, type Filters } from './logic';

const ANY = '__any__';
const DOT: Record<string, string> = { pink: 'bg-[#d92d20]', yellow: 'bg-[#f79009]', green: 'bg-[#12b76a]' };
const TAG: Record<string, string> = {
  stop: 'bg-danger-bg text-destructive',
  live: 'bg-secondary text-primary',
  other: 'bg-muted text-muted-foreground',
  pink: 'bg-[#fdecec] text-[#c62828]',
  yellow: 'bg-[#fff6db] text-[#9a6b00]',
  green: 'bg-[#e8f5e9] text-[#2e7d32]',
};
const TODAY: Record<string, string> = { pink: 'Emergency', yellow: 'Seen today', green: 'Home care' };
const STATUSES = [
  ['', 'Any status'],
  ['attention', 'Needs attention'],
  ['active', 'In progress'],
  ['complete', 'Finished'],
  ['stopped', 'Stopped'],
  ['mine', 'My cases'],
  ['unassigned', 'Not taken yet'],
  ['differs', 'Would differ today'],
] as const;
const OUTCOMES = [
  ['', 'Any outcome'],
  ['pink', 'Emergency'],
  ['yellow', 'Seen today'],
  ['green', 'Home care'],
  ['not_covered', 'Not covered'],
] as const;

export type ListOptions = Filters & {
  urgent: boolean;
  byFamily: boolean;
  follow: boolean;
  showFilters: boolean;
};

type Props = {
  cases: CaseSummary[];
  selected: string | null;
  expanded: Set<string>;
  options: ListOptions;
  onOptions: (o: Partial<ListOptions>) => void;
  onSelect: (id: string) => void;
  onToggleFamily: (family: string) => void;
};

const dot = (c: CaseSummary) =>
  c.state === 'complete' ? (DOT[c.colour ?? ''] ?? 'bg-gray-300') : 'bg-gray-300';

function Tag({ c }: { c: CaseSummary }) {
  const t = tagOf(c);
  return (
    <span className={cn('rounded-full px-2 py-px text-[11px] font-semibold whitespace-nowrap', TAG[t.tone])}>
      {t.label}
    </span>
  );
}

/** Who is looking after a case, in the list: "Dr. Hina", or "Reviewed". */
function Assignee({ c }: { c: CaseSummary }) {
  const a = c.assignment;
  if (!a) return null;
  return (
    <span>
      {' · '}
      {a.status === 'reviewed' ? 'Reviewed' : a.assignee_name}
    </span>
  );
}

function Simple(SelectProps: {
  label: string;
  value: string;
  options: readonly (readonly [string, string])[];
  onChange: (v: string) => void;
}) {
  const { label, value, options, onChange } = SelectProps;
  return (
    <Select value={value || ANY} onValueChange={(v) => onChange(v === ANY ? '' : v)}>
      <SelectTrigger size="sm" className="w-full" aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map(([v, l]) => (
          <SelectItem key={v || ANY} value={v || ANY}>
            {l}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** The conversations: searched, filtered, sorted, and by family or every one. */
export function CaseList({
  cases,
  selected,
  expanded,
  options: o,
  onOptions,
  onSelect,
  onToggleFamily,
}: Props) {
  const me = useCurrentUser();
  const shown = cases.filter((c) => matches(c, o, me.id));
  // "Would differ today" is for the doctors who would phone a family, and administrators.
  const reviews = me.roles.some((r) => r === 'doctor' || r === 'system_admin');
  const statuses = STATUSES.filter(([v]) => v !== 'differs' || reviews);
  // A staff member who works in more than one programme can narrow the list to one.
  const many = me.programmes.length > 1 || me.roles.includes('system_admin');
  const all = useProgrammes();
  const nFilters = Number(Boolean(o.status)) + Number(Boolean(o.outcome)) + Number(Boolean(o.programme));

  const row = (c: CaseSummary, nested: boolean) => (
    <button
      key={c.id}
      type="button"
      onClick={() => onSelect(c.id)}
      aria-current={c.id === selected ? 'true' : undefined}
      className={cn(
        'grid w-full grid-cols-[10px_1fr_auto] items-center gap-x-2 border-t px-3 py-2 text-left text-[13px] hover:bg-muted/60',
        nested && 'bg-muted/30 pl-6',
        c.id === selected && 'bg-secondary',
      )}
    >
      <i aria-hidden="true" className={cn('size-2 rounded-full', dot(c))} />
      <b className="truncate">
        {nested ? (
          when(c.last_at)
        ) : (
          <>
            {c.case_number} · {c.patient}
          </>
        )}
      </b>
      <Tag c={c} />
      <small className="text-muted-foreground col-start-2 col-end-4 truncate">
        {nested ? (
          `${c.case_number} · ${c.patient}${c.progress ? ` · ${c.progress}` : ''}`
        ) : (
          <>
            {c.relation && `${c.relation} `}
            {many && `${programmeName(all, c.programme)} · `}
            {c.who} · {when(c.last_at)}
            {c.progress && ` · ${c.progress}`}
            <Assignee c={c} />
            {o.status === 'differs' && c.differs_today && (
              <span className="text-destructive"> · Today's rules: {TODAY[c.differs_today]}</span>
            )}
          </>
        )}
      </small>
    </button>
  );

  return (
    <div>
      <div className="grid gap-2 border-b p-3">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
            <Input
              type="search"
              value={o.q}
              onChange={(e) => onOptions({ q: e.target.value })}
              placeholder="Search case number, initials or last 4 digits"
              aria-label="Search conversations"
              className="h-8 pl-8"
            />
          </div>
          <Button
            size="sm"
            variant={nFilters ? 'secondary' : 'outline'}
            aria-expanded={o.showFilters}
            onClick={() => onOptions({ showFilters: !o.showFilters })}
          >
            {nFilters ? `Filters (${String(nFilters)})` : 'Filters'}
          </Button>
        </div>
        {o.showFilters && (
          <div className="grid gap-2">
            <div className="grid grid-cols-2 gap-2">
              <Simple
                label="Status"
                value={o.status}
                options={statuses}
                onChange={(status) => onOptions({ status })}
              />
              <Simple
                label="Outcome"
                value={o.outcome}
                options={OUTCOMES}
                onChange={(outcome) => onOptions({ outcome })}
              />
              {many && (
                <Simple
                  label="Programme"
                  value={o.programme ?? ''}
                  options={[
                    ['', 'Every programme'],
                    ...all.map((p): readonly [string, string] => [p.id, p.name]),
                  ]}
                  onChange={(programme) => onOptions({ programme })}
                />
              )}
              <Simple
                label="Sort"
                value={o.urgent ? 'urgent' : 'recent'}
                options={[
                  ['recent', 'Newest first'],
                  ['urgent', 'Most urgent first'],
                ]}
                onChange={(v) => onOptions({ urgent: v === 'urgent' })}
              />
              <Simple
                label="Show"
                value={o.byFamily ? 'family' : 'all'}
                options={[
                  ['family', 'By family'],
                  ['all', 'Every conversation'],
                ]}
                onChange={(v) => onOptions({ byFamily: v === 'family' })}
              />
            </div>
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={o.follow}
                onChange={(e) => onOptions({ follow: e.target.checked })}
              />
              Follow live (open each new conversation)
            </label>
          </div>
        )}
      </div>
      {shown.length === 0 ? (
        <p className="text-muted-foreground p-4 text-center text-[13px]">No conversations match.</p>
      ) : !o.byFamily ? (
        sortCases(shown, o.urgent).map((c) => row(c, false))
      ) : (
        groupByFamily(shown, cases, o.urgent).map((g) => {
          const c = g.latest;
          // Each person the family's cases are about, once (their chatbot's `subject`).
          const people = [...new Map(g.all.map((x) => [`${x.programme}:${x.subject}`, x])).values()];
          const open = expanded.has(g.family);
          const many = g.all.length > 1;
          const current = c.id === selected || (open && g.shown.some((x) => x.id === selected));
          return (
            <div key={g.family}>
              <button
                type="button"
                aria-expanded={many ? open : undefined}
                onClick={() => {
                  // Several conversations: expand too. Either way, open the one this row shows (its
                  // dot and outcome), not simply the family's newest, which a filter may have hidden.
                  if (many) onToggleFamily(g.family);
                  onSelect(c.id);
                }}
                className={cn(
                  'grid w-full grid-cols-[10px_1fr_auto] items-center gap-x-2 border-t px-3 py-2 text-left text-[13px] hover:bg-muted/60',
                  current && 'bg-secondary',
                )}
              >
                <i aria-hidden="true" className={cn('size-2 rounded-full', dot(c))} />
                <span className="truncate">
                  <span className="text-muted-foreground">{c.case_number} · </span>
                  {people.map((k, i) => (
                    <span key={`${k.programme}:${k.subject}`}>
                      {i > 0 && ', '}
                      <b>{k.patient}</b>
                      {k.subject_note && (
                        <i className="text-muted-foreground not-italic"> {k.subject_note}</i>
                      )}
                    </span>
                  ))}
                </span>
                <span className="text-muted-foreground text-xs">{when(c.last_at)}</span>
                <span className="text-muted-foreground col-start-2 truncate text-xs">
                  {c.who}
                  <Assignee c={c} />
                  {o.status === 'differs' && c.differs_today && (
                    <span className="text-destructive"> · Today's rules: {TODAY[c.differs_today]}</span>
                  )}
                  {many && (
                    <span className="text-primary">
                      {' · '}+{g.all.length - 1} earlier{' '}
                      {open ? (
                        <ChevronDownIcon className="inline size-3" />
                      ) : (
                        <ChevronRightIcon className="inline size-3" />
                      )}
                    </span>
                  )}
                  {recentEmergency(g.all) && !(c.state === 'complete' && c.colour === 'pink') && (
                    <span className="text-destructive" title="An emergency outcome in the last 7 days">
                      {' · '}Recent emergency
                    </span>
                  )}
                </span>
                <Tag c={c} />
              </button>
              {open && g.shown.map((x) => row(x, true))}
            </div>
          );
        })
      )}
    </div>
  );
}
