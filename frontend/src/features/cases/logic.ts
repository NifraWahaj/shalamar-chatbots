import type { Me } from '@/features/auth/api';
import type { ProgrammeInfo } from '@/features/staff/programmes';

import type { CaseSummary } from './api';
import { LOOK, urgency } from './colours';

const HOUR = 3600 * 1000;

const ago = (iso: string, now: number) => now - new Date(iso).getTime();
export const plural = (n: number, word: string) => `${String(n)} ${word}${n === 1 ? '' : 's'}`;

/** A finished case that was an emergency, whatever its chatbot calls that. */
export const isEmergency = (c: CaseSummary) => c.state === 'complete' && c.outcome?.colour === 'red';

/** The programmes whose cases a staff member sees; an administrator, every one. */
export const programmesOf = (me: Me, all: readonly ProgrammeInfo[]) =>
  me.roles.includes('system_admin') ? all : all.filter((p) => me.programmes.includes(p.id));

/**
 * Worth a person's attention now: what its chatbot says needs one (the paediatric chatbot: the
 * family cannot get to the emergency, a check-in in trouble), a stopped family still writing, a
 * recent emergency, or a conversation that went quiet part-way through.
 */
export function needsAttention(c: CaseSummary, now = Date.now()): boolean {
  if (c.attention) return true;
  if (c.stopped_at && c.since_stop) return true;
  if (isEmergency(c) && ago(c.completed_at ?? c.last_at, now) < 6 * HOUR) return true;
  if (
    c.state === 'active' &&
    !c.stopped_at &&
    ago(c.last_at, now) > 0.5 * HOUR &&
    ago(c.last_at, now) < 24 * HOUR
  )
    return true;
  return false;
}

/** Why a case is on the "Needs attention" list. */
export function attentionReason(c: CaseSummary): string {
  if (c.attention) return c.attention;
  if (c.stopped_at && c.since_stop) return `Stopped, ${String(c.since_stop)} unanswered`;
  if (isEmergency(c)) return 'Emergency outcome';
  return 'No reply mid-assessment';
}

export const EMERGENCY = 'emergency';
export const NOT_COVERED = 'not_covered';

/** What the outcome filter offers: emergencies of every programme together, then each programme's own
 * outcomes, under its name where there are several. */
export function outcomeOptions(programmes: readonly ProgrammeInfo[]): [string, string][] {
  const own = programmes.flatMap((p) =>
    p.outcomes
      .filter((o) => o.colour !== 'red')
      .map((o): [string, string] => [
        `${p.id}:${o.id}`,
        programmes.length > 1 ? `${o.label} · ${p.name}` : o.label,
      ]),
  );
  return [['', 'Any outcome'], [EMERGENCY, 'Emergency'], ...own, [NOT_COVERED, 'Not covered']];
}

function hasOutcome(c: CaseSummary, wanted: string): boolean {
  if (wanted === NOT_COVERED) return c.not_covered;
  if (c.state !== 'complete' || c.not_covered) return false;
  return wanted === EMERGENCY ? isEmergency(c) : wanted === `${c.programme}:${c.outcome?.id ?? ''}`;
}

export type Filters = { status: string; outcome: string; q: string; programme?: string };

export function matches(c: CaseSummary, f: Filters, meId: string, now = Date.now()): boolean {
  const a = c.assignment;
  switch (f.status) {
    case 'attention':
      if (!needsAttention(c, now)) return false;
      break;
    case 'active':
      if (c.state !== 'active' || c.stopped_at) return false;
      break;
    case 'complete':
      if (c.state !== 'complete') return false;
      break;
    case 'stopped':
      if (!c.stopped_at) return false;
      break;
    case 'mine':
      if (!(a && a.assignee_id === meId && a.status !== 'reviewed')) return false;
      break;
    case 'unassigned':
      if (a) return false;
      break;
    case 'differs':
      // Told one colour, but today's rules would give the same answers another: for a doctor
      // to decide whether to phone the family. What the family was told never changes.
      if (!c.differs_today) return false;
      break;
  }
  if (f.programme && c.programme !== f.programme) return false;
  if (f.outcome && !hasOutcome(c, f.outcome)) return false;
  const q = f.q.trim().toLowerCase();
  // Lists hold initials and a case number, never a name or MR number (the case page has those).
  return (
    !q || c.case_number.toLowerCase().includes(q) || c.patient.toLowerCase().includes(q) || c.who.includes(q)
  );
}

/** What a finished case came to, in its chatbot's words. */
export const outcomeName = (c: CaseSummary) =>
  c.not_covered ? 'Not covered' : (c.outcome?.label ?? 'No outcome');

const TAG = {
  stop: 'bg-danger-bg text-destructive',
  live: 'bg-secondary text-primary',
  other: 'bg-muted text-muted-foreground',
};

/** The tag beside a case: stopped, in progress, or its outcome in its colour. */
export function tagOf(c: CaseSummary): { look: string; label: string } {
  if (c.stopped_at)
    return { look: TAG.stop, label: `Stopped${c.since_stop ? ` · ${String(c.since_stop)} new` : ''}` };
  if (c.state === 'abandoned') return { look: TAG.other, label: 'Left unfinished' };
  if (c.state !== 'complete') return { look: TAG.live, label: 'In progress' };
  return {
    look: c.outcome && !c.not_covered ? LOOK[c.outcome.colour].tag : TAG.other,
    label: outcomeName(c),
  };
}

/** The dot beside a case: grey until it has an outcome. */
export const dotOf = (c: CaseSummary) =>
  c.state === 'complete' && c.outcome ? LOOK[c.outcome.colour].dot : 'bg-gray-300';

const newestFirst = (a: CaseSummary, b: CaseSummary) =>
  new Date(b.last_at).getTime() - new Date(a.last_at).getTime();

/** Newest first, or (urgent) by the colour of the outcome, most urgent first. */
export function sortCases(rows: CaseSummary[], urgent: boolean): CaseSummary[] {
  return [...rows].sort((a, b) => {
    if (urgent) {
      const d = urgency(a.outcome?.colour) - urgency(b.outcome?.colour);
      if (d) return d;
    }
    return newestFirst(a, b);
  });
}

export type FamilyGroup = { family: string; shown: CaseSummary[]; all: CaseSummary[]; latest: CaseSummary };

/** Whose case it is; a number with no registered family is a family of its own. */
export const familyOf = (c: CaseSummary) => c.family || c.id;

/** The shown cases by family, each family led by its latest conversation. */
export function groupByFamily(shown: CaseSummary[], every: CaseSummary[], urgent: boolean): FamilyGroup[] {
  const groups = new Map<string, FamilyGroup>();
  for (const c of [...shown].sort(newestFirst)) {
    const family = familyOf(c);
    const g = groups.get(family);
    if (g) g.shown.push(c);
    else {
      const all = every.filter((x) => familyOf(x) === family).sort(newestFirst);
      groups.set(family, { family, shown: [c], all, latest: c });
    }
  }
  const rank = new Map(
    sortCases(
      [...groups.values()].map((g) => g.latest),
      urgent,
    ).map((c, i) => [c.id, i]),
  );
  return [...groups.values()].sort((a, b) => (rank.get(a.latest.id) ?? 0) - (rank.get(b.latest.id) ?? 0));
}

/** "Dr. Noor Fatima" -> "Dr. Noor", "Sara Khan" -> "Sara": a title stays with the first name. */
export function greetName(name: string): string {
  const [first = '', second] = name.trim().split(/\s+/);
  return /^(dr|prof|mr|mrs|ms|miss)\.?$/i.test(first) && second ? `${first} ${second}` : first;
}

export function greeting(hour: number): string {
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
}

export type Tally = { name: string; total: number; counts: { label: string; dot: string; n: number }[] };

/** What the conversations finished in the last 7 days came to, for each programme, in its own words. */
export function weekTally(
  cases: CaseSummary[],
  programmes: readonly ProgrammeInfo[],
  now = Date.now(),
): Tally[] {
  const week = cases.filter((c) => c.state === 'complete' && ago(c.last_at, now) < 7 * 24 * HOUR);
  return programmes.map((p) => {
    const mine = week.filter((c) => c.programme === p.id);
    const came = (id: string) => mine.filter((c) => !c.not_covered && c.outcome?.id === id).length;
    const none = mine.filter((c) => !c.not_covered && !c.outcome).length;
    return {
      name: p.name,
      total: mine.length,
      counts: [
        ...p.outcomes.map((o) => ({ label: o.label, dot: LOOK[o.colour].dot, n: came(o.id) })),
        { label: 'Not covered', dot: 'bg-gray-400', n: mine.filter((c) => c.not_covered).length },
        ...(none ? [{ label: 'No outcome', dot: 'bg-gray-300', n: none }] : []),
      ],
    };
  });
}

/** An emergency in this family in the last 7 days (shown when the latest is not one). */
export const recentEmergency = (all: CaseSummary[], now = Date.now()) =>
  all.some((x) => isEmergency(x) && ago(x.completed_at ?? x.last_at, now) < 7 * 24 * HOUR);
