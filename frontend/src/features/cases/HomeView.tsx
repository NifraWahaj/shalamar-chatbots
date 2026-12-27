import { useCurrentUser } from '@/features/auth/current-user';
import { programmesOf, useProgrammes } from '@/features/staff/programmes';
import { when } from '@/lib/format';
import { cn } from '@/lib/utils';

import type { CaseSummary } from './api';
import {
  attentionReason,
  dotOf,
  EMERGENCY,
  greetName,
  greeting,
  isEmergency,
  needsAttention,
  outcomeName,
  plural,
  weekTally,
  type Tally,
} from './logic';

type Props = {
  cases: CaseSummary[];
  onOpen: (id: string) => void;
  onFilter: (status: string, outcome: string) => void;
};

function Row({
  c,
  why,
  hot,
  onOpen,
}: {
  c: CaseSummary;
  why: string;
  hot?: boolean;
  onOpen: (id: string) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(c.id)}
      className="hover:bg-muted/60 grid w-full grid-cols-[10px_1fr_auto] items-center gap-2.5 border-t px-3 py-2 text-left first:border-t-0"
    >
      <i aria-hidden="true" className={cn('size-2 rounded-full', dotOf(c))} />
      <span className="min-w-0 truncate">
        <b>
          {c.case_number} · {c.patient}
        </b>{' '}
        <small className="text-muted-foreground">
          {c.who} · {when(c.last_at)}
        </small>
      </span>
      <span className={cn('text-xs', hot ? 'text-destructive font-semibold' : 'text-muted-foreground')}>
        {why}
      </span>
    </button>
  );
}

/** What one programme's cases came to in the week: a bar in their colours, and each with its number. */
function Week({ t, named }: { t: Tally; named: boolean }) {
  const some = t.counts.filter((o) => o.n);
  return (
    <div>
      {named && <h3 className="mb-1.5 text-xs font-semibold">{t.name}</h3>}
      <div
        className="flex h-3 overflow-hidden rounded-full"
        role="img"
        aria-label={`Outcomes in the last 7 days${named ? `, ${t.name}` : ''}`}
      >
        {some.map((o, i) => (
          <span
            key={o.label}
            // Two outcomes may share a colour: a line keeps them apart.
            className={cn(o.dot, some[i - 1]?.dot === o.dot && 'border-l-2 border-white')}
            style={{ flex: o.n }}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-xs">
        {t.counts.map((o) => (
          <span key={o.label} className="flex items-center gap-1">
            <i aria-hidden="true" className={cn('size-2 rounded-full', o.dot)} />
            {o.label} <b>{o.n}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

/** The first screen: what needs looking at, before a case is picked. */
export function HomeView({ cases, onOpen, onFilter }: Props) {
  const me = useCurrentUser();
  const now = new Date();
  const today = now.toDateString();
  const todays = cases.filter((c) => new Date(c.last_at).toDateString() === today);
  const urgentFirst = (c: CaseSummary) => (attentionReason(c).startsWith('Emergency:') ? 0 : 1);
  const attention = cases.filter((c) => needsAttention(c)).sort((a, b) => urgentFirst(a) - urgentFirst(b));
  const done = todays.filter((c) => c.state === 'complete');
  const emergencies = done.filter(isEmergency);
  const live = cases.filter((c) => c.state === 'active' && !c.stopped_at);
  const stopped = cases.filter((c) => c.stopped_at);
  const mine = programmesOf(me, useProgrammes());
  const week = weekTally(cases, mine).filter((t) => t.total > 0);

  const stats = [
    {
      n: attention.length,
      label: 'Need attention',
      sub: 'Check-ins, stopped chats, emergencies',
      tone: attention.length ? 'text-destructive' : '',
      status: 'attention',
      outcome: '',
    },
    {
      n: emergencies.length,
      label: 'Emergency today',
      sub: 'Sent to the emergency department',
      tone: 'text-[#c62828]',
      status: '',
      outcome: EMERGENCY,
    },
    {
      n: todays.length,
      label: 'Conversations today',
      sub: `${String(done.length)} finished`,
      tone: 'text-primary',
      status: '',
      outcome: '',
    },
    {
      n: live.length,
      label: 'In progress',
      sub: stopped.length ? `${String(stopped.length)} stopped by staff` : 'Families still answering',
      tone: '',
      status: 'active',
      outcome: '',
    },
  ];

  return (
    <div className="grid gap-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">
          {greeting(now.getHours())}
          {me.name && `, ${greetName(me.name)}`}
        </h1>
        <p className="text-muted-foreground">
          {now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })} ·{' '}
          {attention.length
            ? `${plural(attention.length, 'conversation')} to look at`
            : 'nothing needs your attention'}
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {stats.map((s) => (
          <button
            key={s.label}
            type="button"
            onClick={() => onFilter(s.status, s.outcome)}
            className="bg-card hover:border-primary rounded-xl border p-3 text-left"
          >
            <span className="text-muted-foreground block text-xs font-semibold">{s.label}</span>
            <b className={cn('block text-2xl', s.tone)}>{s.n}</b>
            <small className="text-muted-foreground">{s.sub}</small>
          </button>
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <section>
          <h2 className="mb-2 text-[13px] font-semibold">Needs attention</h2>
          <div className="bg-card overflow-hidden rounded-xl border">
            {attention.length ? (
              attention.map((c) => <Row key={c.id} c={c} why={attentionReason(c)} hot onOpen={onOpen} />)
            ) : (
              <p className="text-muted-foreground p-3">No cases need attention.</p>
            )}
          </div>
          {live.length > 0 && (
            <>
              <h2 className="mt-4 mb-2 text-[13px] font-semibold">In progress</h2>
              <div className="bg-card overflow-hidden rounded-xl border">
                {live.slice(0, 8).map((c) => (
                  <Row
                    key={c.id}
                    c={c}
                    why={c.progress ? `${c.progress} so far` : 'In progress'}
                    onOpen={onOpen}
                  />
                ))}
              </div>
            </>
          )}
        </section>
        <section>
          <h2 className="mb-2 text-[13px] font-semibold">Outcomes in the last 7 days</h2>
          <div className="bg-card rounded-xl border p-3">
            {week.length ? (
              <div className="grid gap-4">
                {week.map((t) => (
                  <Week key={t.name} t={t} named={mine.length > 1} />
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground text-xs">No cases completed in the last 7 days.</p>
            )}
          </div>
          <h2 className="mt-4 mb-2 text-[13px] font-semibold">Latest completed cases</h2>
          <div className="bg-card overflow-hidden rounded-xl border">
            {cases.filter((c) => c.state === 'complete').length ? (
              cases
                .filter((c) => c.state === 'complete')
                .slice(0, 6)
                .map((c) => <Row key={c.id} c={c} why={outcomeName(c)} onOpen={onOpen} />)
            ) : (
              <p className="text-muted-foreground p-3 text-xs">No completed cases.</p>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
