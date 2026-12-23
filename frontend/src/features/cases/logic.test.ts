import { clinic, EMERGENCY, HOME_CARE, NOW, paediatrics, SEEN_TODAY, summary } from '@/test/cases-fixtures';

import { LOOK } from './colours';
import {
  attentionReason,
  greetName,
  groupByFamily,
  matches,
  outcomeOptions,
  needsAttention,
  sortCases,
  tagOf,
  weekTally,
} from './logic';

const ago = (h: number) => new Date(NOW - h * 3600 * 1000).toISOString();
const none = { status: '', outcome: '', q: '' };

describe('would differ today', () => {
  it('lists only the cases whose answers today’s rules would give another colour', () => {
    const f = { status: 'differs', outcome: '', q: '' };
    expect(matches(summary('a', { differs_today: SEEN_TODAY }), f, 'me', NOW)).toBe(true);
    expect(matches(summary('b', { differs_today: null }), f, 'me', NOW)).toBe(false);
  });
});

describe('needs attention', () => {
  it('what its chatbot says needs a person comes first of all', () => {
    const c = summary('a', {
      outcome: EMERGENCY,
      attention: "Emergency: family can't get there, phone them",
    });
    expect(needsAttention(c, NOW)).toBe(true);
    expect(attentionReason(c)).toBe("Emergency: family can't get there, phone them");
  });
  it('a stopped family still writing, a recent emergency', () => {
    expect(attentionReason(summary('a', { stopped_at: ago(1), since_stop: 2 }))).toBe(
      'Stopped, 2 unanswered',
    );
    expect(needsAttention(summary('a', { outcome: EMERGENCY, completed_at: ago(3) }), NOW)).toBe(true);
    expect(
      needsAttention(summary('a', { outcome: EMERGENCY, completed_at: ago(7), last_at: ago(7) }), NOW),
    ).toBe(false);
  });
  it('a check that went quiet part-way, between half an hour and a day', () => {
    const quiet = (h: number) => summary('a', { state: 'active', outcome: null, last_at: ago(h) });
    expect(needsAttention(quiet(0.2), NOW)).toBe(false);
    expect(attentionReason(quiet(2))).toBe('No reply mid-assessment');
    expect(needsAttention(quiet(30), NOW)).toBe(false);
  });
});

describe('filters', () => {
  it('by my cases and not taken yet', () => {
    const mine = summary('a', {
      assignment: { assignee_id: 'me', assignee_name: 'Me', status: 'assigned' },
    });
    expect(matches(mine, { ...none, status: 'mine' }, 'me', NOW)).toBe(true);
    expect(matches(mine, { ...none, status: 'unassigned' }, 'me', NOW)).toBe(false);
  });
  it('by outcome, with not covered apart', () => {
    expect(
      matches(summary('a', { outcome: HOME_CARE }), { ...none, outcome: 'paediatrics:home_care' }, 'me', NOW),
    ).toBe(true);
    expect(
      matches(
        summary('a', { outcome: HOME_CARE, not_covered: true }),
        { ...none, outcome: 'paediatrics:home_care' },
        'me',
        NOW,
      ),
    ).toBe(false);
    expect(matches(summary('a', { not_covered: true }), { ...none, outcome: 'not_covered' }, 'me', NOW)).toBe(
      true,
    );
  });
  it('by case number, initials or the last four digits (lists hold no names or MR numbers)', () => {
    const c = summary('a');
    expect(['p-0001', 'h.', '2223'].map((q) => matches(c, { ...none, q }, 'me', NOW))).toEqual([
      true,
      true,
      true,
    ]);
    expect(matches(c, { ...none, q: 'zain' }, 'me', NOW)).toBe(false);
  });

  it('by programme', () => {
    const c = summary('a');
    expect(matches(c, { ...none, programme: 'paediatrics' }, 'me', NOW)).toBe(true);
    expect(matches(c, { ...none, programme: 'another' }, 'me', NOW)).toBe(false);
  });
});

it('tags a case by where it stands', () => {
  expect(tagOf(summary('a', { stopped_at: ago(1), since_stop: 3 }))).toMatchObject({
    label: 'Stopped · 3 new',
  });
  expect(tagOf(summary('a', { state: 'active' }))).toMatchObject({ label: 'In progress' });
  // A check the family chose not to carry on with ("Start again") is not in progress.
  expect(tagOf(summary('a', { state: 'abandoned' }))).toMatchObject({ label: 'Left unfinished' });
  expect(matches(summary('a', { state: 'abandoned' }), { ...none, status: 'active' }, 'me', NOW)).toBe(false);
  expect(tagOf(summary('a', { outcome: EMERGENCY }))).toEqual({
    look: LOOK.red.tag,
    label: 'Emergency',
  });
});

it('sorts newest first, or emergencies first when urgent', () => {
  const rows = [
    summary('g', { outcome: HOME_CARE, last_at: ago(1) }),
    summary('p', { outcome: EMERGENCY, last_at: ago(5) }),
  ];
  expect(sortCases(rows, false).map((c) => c.id)).toEqual(['g', 'p']);
  expect(sortCases(rows, true).map((c) => c.id)).toEqual(['p', 'g']);
});

it("groups a family's conversations under the latest", () => {
  const rows = [
    summary('old', { last_at: ago(30) }),
    summary('new', { last_at: ago(1) }),
    summary('other', { family: 'fam-2', last_at: ago(5) }),
  ];
  const groups = groupByFamily(rows, rows, false);
  expect(groups.map((g) => [g.family, g.latest.id, g.all.length])).toEqual([
    ['fam-1', 'new', 2],
    ['fam-2', 'other', 1],
  ]);
});

it('keeps cases of numbers with no registered family apart', () => {
  const rows = [summary('a', { family: '' }), summary('b', { family: '' })];
  expect(groupByFamily(rows, rows, false)).toHaveLength(2);
});

it('greets by first name, keeping a title', () => {
  expect(greetName('Dr. Noor Fatima')).toBe('Dr. Noor');
  expect(greetName('Sara Khan')).toBe('Sara');
});

const inClinic = (id: string, came: number, extra = {}) =>
  summary(id, { programme: 'clinic', outcome: clinic.outcomes[came], ...extra });

it('tallies the last 7 days, each programme in its own words', () => {
  const rows = [
    summary('a', { outcome: EMERGENCY }),
    summary('b', { not_covered: true }),
    summary('c', { last_at: ago(24 * 8) }),
    inClinic('d', 1),
    inClinic('e', 1),
    inClinic('f', 5),
    inClinic('g', 0, { outcome: null }),
  ];
  const [children, other] = weekTally(rows, [paediatrics, clinic], NOW);
  expect(children?.counts.map((o) => [o.label, o.n])).toEqual([
    ['Emergency', 1],
    ['Seen today', 0],
    ['Home care', 0],
    ['Not covered', 1],
  ]);
  expect(other?.total).toBe(4);
  expect(other?.counts.filter((o) => o.n).map((o) => [o.label, o.n])).toEqual([
    ['Seen within two days', 2],
    ['Advice only', 1],
    ['No outcome', 1],
  ]);
});

describe('a programme with outcomes of its own', () => {
  it('shows them in its words and its colours', () => {
    expect(tagOf(inClinic('a', 1))).toEqual({ look: LOOK.orange.tag, label: 'Seen within two days' });
    expect(tagOf(inClinic('b', 5)).label).toBe('Advice only');
  });
  it('offers one programme’s plainly, and several under their names', () => {
    expect(outcomeOptions([paediatrics]).map(([, l]) => l)).toEqual([
      'Any outcome',
      'Emergency',
      'Seen today',
      'Home care',
      'Not covered',
    ]);
    const both = outcomeOptions([paediatrics, clinic]).map(([, l]) => l);
    expect(both).toContain('Seen this week · Clinic');
    expect(both.filter((l) => l.startsWith('Emergency'))).toHaveLength(1);
  });
  it('finds every programme’s emergencies together, and any other outcome apart', () => {
    const rows = [summary('p', { outcome: EMERGENCY }), inClinic('c', 0), inClinic('w', 2), inClinic('n', 3)];
    const found = (outcome: string) =>
      rows.filter((c) => matches(c, { ...none, outcome }, 'me', NOW)).map((c) => c.id);
    expect(found('emergency')).toEqual(['p', 'c']);
    expect(found('clinic:this_week')).toEqual(['w']);
  });
  it('sorts by colour across programmes, the most urgent first', () => {
    const rows = [
      inClinic('blue', 5),
      summary('green'),
      inClinic('orange', 1),
      summary('yellow', { outcome: SEEN_TODAY }),
    ];
    expect(sortCases(rows, true).map((c) => c.id)).toEqual(['orange', 'yellow', 'green', 'blue']);
  });
});
