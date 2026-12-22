import { NOW, summary } from '@/test/cases-fixtures';
import { checkin } from '@/test/factories';

import {
  attentionReason,
  greetName,
  groupByFamily,
  matches,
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
    expect(matches(summary('a', { differs_today: 'yellow' }), f, 'me', NOW)).toBe(true);
    expect(matches(summary('b', { differs_today: null }), f, 'me', NOW)).toBe(false);
  });
});

describe('needs attention', () => {
  it('a family who cannot get to the emergency comes first of all', () => {
    const c = summary('a', { colour: 'pink', cannot_go_at: ago(1) });
    expect(needsAttention(c, NOW)).toBe(true);
    expect(attentionReason(c, NOW)).toBe("Emergency: family can't get there, phone them");
  });
  it('a check-in in trouble, a stopped family still writing, a recent emergency', () => {
    expect(attentionReason(summary('a', { checkin: checkin('staff_call') }), NOW)).toBe(
      'Check-in: phone the family',
    );
    expect(attentionReason(summary('a', { stopped_at: ago(1), since_stop: 2 }), NOW)).toBe(
      'Stopped, 2 unanswered',
    );
    expect(needsAttention(summary('a', { colour: 'pink', completed_at: ago(3) }), NOW)).toBe(true);
    expect(needsAttention(summary('a', { colour: 'pink', completed_at: ago(7), last_at: ago(7) }), NOW)).toBe(
      false,
    );
  });
  it('a check that went quiet part-way, between half an hour and a day', () => {
    const quiet = (h: number) => summary('a', { state: 'active', colour: null, last_at: ago(h) });
    expect(needsAttention(quiet(0.2), NOW)).toBe(false);
    expect(attentionReason(quiet(2), NOW)).toBe('No reply mid-assessment');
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
    expect(matches(summary('a', { colour: 'green' }), { ...none, outcome: 'green' }, 'me', NOW)).toBe(true);
    expect(
      matches(summary('a', { colour: 'green', not_covered: true }), { ...none, outcome: 'green' }, 'me', NOW),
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
    const d = summary('d', { programme: 'diabetes', case_number: 'D-0001' });
    expect(matches(d, { ...none, programme: 'diabetes' }, 'me', NOW)).toBe(true);
    expect(matches(d, { ...none, programme: 'paediatrics' }, 'me', NOW)).toBe(false);
  });
});

it('tags a case by where it stands', () => {
  expect(tagOf(summary('a', { stopped_at: ago(1), since_stop: 3 }))).toEqual({
    tone: 'stop',
    label: 'Stopped · 3 new',
  });
  expect(tagOf(summary('a', { state: 'active' }))).toEqual({ tone: 'live', label: 'In progress' });
  // A check the family chose not to carry on with ("Start again") is not in progress.
  expect(tagOf(summary('a', { state: 'abandoned' }))).toEqual({ tone: 'other', label: 'Left unfinished' });
  expect(matches(summary('a', { state: 'abandoned' }), { ...none, status: 'active' }, 'me', NOW)).toBe(false);
  expect(tagOf(summary('a', { colour: 'pink' }))).toEqual({ tone: 'pink', label: 'Emergency' });
});

it('sorts newest first, or emergencies first when urgent', () => {
  const rows = [
    summary('g', { colour: 'green', last_at: ago(1) }),
    summary('p', { colour: 'pink', last_at: ago(5) }),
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

it('greets by first name, keeping a title', () => {
  expect(greetName('Dr. Noor Fatima')).toBe('Dr. Noor');
  expect(greetName('Sara Khan')).toBe('Sara');
});

it('tallies the last 7 days of outcomes', () => {
  const rows = [
    summary('a', { colour: 'pink' }),
    summary('b', { not_covered: true }),
    summary('c', { last_at: ago(24 * 8) }),
  ];
  expect(weekTally(rows, NOW)).toEqual({ pink: 1, yellow: 0, green: 0, other: 1 });
});
