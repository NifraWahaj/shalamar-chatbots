import type { Alert } from './api';
import { alertLink, countLabel, freshAlerts } from './logic';

const alert = (id: number, seen = false): Alert => ({
  id,
  at: '2025-10-25T09:00:00+00:00',
  kind: 'quiet',
  level: 'warn',
  title: `Alert ${id}`,
  detail: '',
  subject: null,
  family: '',
  seen_at: seen ? '2025-10-25T09:05:00+00:00' : null,
  seen_by: '',
  programme: 'paediatrics',
  case: null,
});

describe('freshAlerts', () => {
  it('shows nothing as new on the first look', () => {
    expect(freshAlerts([alert(5), alert(4)], null)).toEqual({ fresh: [], newest: 5 });
  });
  it('gives unseen alerts newer than the last one shown, oldest first', () => {
    const { fresh, newest } = freshAlerts([alert(7), alert(6, true), alert(5), alert(4)], 4);
    expect(fresh.map((a) => a.id)).toEqual([5, 7]);
    expect(newest).toBe(7);
  });
  it('never goes backwards when alerts are cleared', () => {
    expect(freshAlerts([], 9)).toEqual({ fresh: [], newest: 9 });
  });
});

describe('alertLink', () => {
  it('opens the case', () => {
    expect(alertLink({ kind: 'quiet', case: 'a b' }, true)).toBe('/admin?id=a%20b');
    expect(alertLink({ kind: 'quiet', case: null }, true)).toBe('/admin');
    // Any programme's case, by its case number (src/shalamar/cases.py).
    expect(alertLink({ kind: 'bot_alert', case: 'S-0001' }, true)).toBe('/admin?id=S-0001');
  });
  it('goes nowhere for someone who cannot open cases', () => {
    expect(alertLink({ kind: 'bot_left_out', case: null }, false)).toBeNull();
  });
});

it('caps the count at 99+', () => {
  expect(countLabel(7)).toBe('7');
  expect(countLabel(120)).toBe('99+');
});
