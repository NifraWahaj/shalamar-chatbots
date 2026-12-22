import type { CaseSummary } from './api';

export const OUTCOME_NAME: Record<string, string> = {
  green: 'Home care',
  yellow: 'Seen today',
  pink: 'Emergency',
};
const RANK: Record<string, number> = { pink: 0, yellow: 1, green: 2 };
const HOUR = 3600 * 1000;

const ago = (iso: string, now: number) => now - new Date(iso).getTime();
export const plural = (n: number, word: string) => `${String(n)} ${word}${n === 1 ? '' : 's'}`;
export const monthsText = (m: number | null | undefined) =>
  m == null ? '' : m < 24 ? `${String(m)} mo` : `${String(Math.floor(m / 12))} yr`;

/** A check-in that needs a person, in words, or ''. */
export function checkinTrouble(c: CaseSummary): string {
  const k = c.checkin;
  if (!k) return '';
  if (k.status === 'staff_call') return 'Check-in: phone the family';
  if (k.status === 'unanswered') return 'Check-in not answered';
  if (k.status === 'answered' && k.outcome && k.outcome !== 'green') return 'Check-in: not improving';
  return '';
}

const cannotGo = (c: CaseSummary, now: number) =>
  Boolean(c.cannot_go_at && ago(c.cannot_go_at, now) < 24 * HOUR);

/**
 * Worth a person's attention now: sent to emergency and the family cannot get there, a
 * check-in in trouble, a stopped family still writing, a recent emergency, or a
 * conversation that went quiet part-way through.
 */
export function needsAttention(c: CaseSummary, now = Date.now()): boolean {
  if (cannotGo(c, now)) return true;
  if (checkinTrouble(c)) return true;
  if (c.stopped_at && c.since_stop) return true;
  if (c.state === 'complete' && c.colour === 'pink' && ago(c.completed_at ?? c.last_at, now) < 6 * HOUR)
    return true;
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
export function attentionReason(c: CaseSummary, now = Date.now()): string {
  if (cannotGo(c, now)) return "Emergency: family can't get there, phone them";
  const k = checkinTrouble(c);
  if (k) return k;
  if (c.stopped_at && c.since_stop) return `Stopped, ${String(c.since_stop)} unanswered`;
  if (c.state === 'complete' && c.colour === 'pink') return 'Emergency outcome';
  return 'No reply mid-assessment';
}

export type Filters = { status: string; outcome: string; q: string; programme?: string };

export const PROGRAMME_NAME: Record<string, string> = {
  paediatrics: "Child's illness",
  diabetes: 'Diabetes',
};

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
  if (f.outcome === 'not_covered' && !c.not_covered) return false;
  if (
    f.outcome &&
    f.outcome !== 'not_covered' &&
    (c.state !== 'complete' || c.colour !== f.outcome || c.not_covered)
  )
    return false;
  const q = f.q.trim().toLowerCase();
  // Lists hold initials and a case number, never a name or MR number (the case page has those).
  return (
    !q || c.case_number.toLowerCase().includes(q) || c.child.toLowerCase().includes(q) || c.who.includes(q)
  );
}

/** The tag beside a case: stopped, in progress, or its outcome. */
export function tagOf(c: CaseSummary): { tone: string; label: string } {
  if (c.stopped_at)
    return { tone: 'stop', label: `Stopped${c.since_stop ? ` · ${String(c.since_stop)} new` : ''}` };
  if (c.state === 'abandoned') return { tone: 'other', label: 'Left unfinished' };
  if (c.state !== 'complete') return { tone: 'live', label: 'In progress' };
  if (c.programme === 'diabetes')
    return c.not_covered
      ? { tone: 'other', label: 'No matching rule' }
      : { tone: c.colour ?? 'other', label: c.outcome_label ?? '' };
  return c.not_covered
    ? { tone: 'other', label: 'Not covered' }
    : { tone: c.colour ?? '', label: OUTCOME_NAME[c.colour ?? ''] ?? '' };
}

const newestFirst = (a: CaseSummary, b: CaseSummary) =>
  new Date(b.last_at).getTime() - new Date(a.last_at).getTime();

/** Newest first, or (urgent) emergencies first, then seen today, home care, the rest. */
export function sortCases(rows: CaseSummary[], urgent: boolean): CaseSummary[] {
  return [...rows].sort((a, b) => {
    if (urgent) {
      const d = (RANK[a.colour ?? ''] ?? 3) - (RANK[b.colour ?? ''] ?? 3);
      if (d) return d;
    }
    return newestFirst(a, b);
  });
}

export type FamilyGroup = { family: string; shown: CaseSummary[]; all: CaseSummary[]; latest: CaseSummary };

/** The shown cases by family, each family led by its latest conversation. */
export function groupByFamily(shown: CaseSummary[], every: CaseSummary[], urgent: boolean): FamilyGroup[] {
  const groups = new Map<string, FamilyGroup>();
  for (const c of [...shown].sort(newestFirst)) {
    const g = groups.get(c.family);
    if (g) g.shown.push(c);
    else {
      const all = every.filter((x) => x.family === c.family).sort(newestFirst);
      groups.set(c.family, { family: c.family, shown: [c], all, latest: c });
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

/** Outcomes of the conversations finished in the last 7 days. */
export function weekTally(cases: CaseSummary[], now = Date.now()) {
  const tally = { pink: 0, yellow: 0, green: 0, other: 0 };
  for (const c of cases) {
    if (c.state !== 'complete' || ago(c.last_at, now) >= 7 * 24 * HOUR) continue;
    const k = c.not_covered || !c.colour ? 'other' : c.colour;
    tally[k] += 1;
  }
  return tally;
}

/** An emergency in this family in the last 7 days (shown when the latest is not one). */
export const recentEmergency = (all: CaseSummary[], now = Date.now()) =>
  all.some(
    (x) =>
      x.state === 'complete' && x.colour === 'pink' && ago(x.completed_at ?? x.last_at, now) < 7 * 24 * HOUR,
  );
