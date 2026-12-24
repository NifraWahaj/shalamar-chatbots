import type { Schemas } from '@/api/client';
import { healthy, healthyForStaff, paused } from '@/test/fixtures';

import { CHATBOT_ROW, OTHER_ROW, summarise } from './summary';

const items = (...states: ('ok' | 'warn' | 'fail')[]): Schemas['SystemStatus'] => ({
  ...healthy,
  state: states.includes('fail') ? 'fail' : states.includes('warn') ? 'warn' : 'ok',
  health: {
    ...healthy.health!,
    items: states.map((state, i) => ({ name: `Check ${i}`, state, detail: '' })),
  },
});

describe('summarise, for an administrator', () => {
  it('says all is well when every check passes', () => {
    const s = summarise(healthy);
    expect(s.state).toBe('ok');
    expect(s.text).toBe('All systems working');
    expect(s.rows[0]).toEqual({ name: CHATBOT_ROW, state: 'ok', detail: 'Running for all families.' });
  });

  it('counts warnings and failures, the server deciding the colour', () => {
    expect(summarise(items('warn'))).toMatchObject({ state: 'warn', text: 'Working, 1 to check' });
    expect(summarise(items('fail', 'fail', 'warn'))).toMatchObject({ state: 'fail', text: '2 problems' });
  });

  it('puts a pause for everyone first, as a failure, with who, why and the note', () => {
    const s = summarise({ ...healthy, state: 'fail', pause: { ...healthy.pause, paused } });
    expect(s.state).toBe('fail');
    expect(s.text).toBe('Chatbot paused for all families');
    expect(s.rows[0]?.detail).toMatch(
      /by Ayesha Admin: Planned update or maintenance \(new rules going in\)\. 1 family has written since/,
    );
  });

  it('names a chatbot paused on its own', () => {
    const chatbots = [
      { programme: 'one', name: 'One', paused },
      { programme: 'two', name: 'Two', paused: null },
    ];
    const s = summarise({ ...healthy, state: 'fail', pause: { ...healthy.pause, chatbots } });
    expect(s.text).toBe('Paused: One');
    expect(s.rows[0]).toMatchObject({ name: CHATBOT_ROW, state: 'fail' });
    expect(s.rows[0]?.detail).toMatch(/^One paused since .* by Ayesha Admin: .* 1 family has written since/);
  });
});

describe('summarise, for everyone else', () => {
  it('shows only the chatbot and the rest of the system, no checks', () => {
    const s = summarise(healthyForStaff);
    expect(s).toMatchObject({ state: 'ok', text: 'All systems working' });
    expect(s.rows.map((r) => r.name)).toEqual([CHATBOT_ROW, OTHER_ROW]);
  });

  it('says something is wrong without saying what', () => {
    const s = summarise({ ...healthyForStaff, state: 'fail' });
    expect(s.text).toBe('Something is not working');
    expect(s.rows[1]?.state).toBe('fail');
    expect(s.rows[1]?.detail).toMatch(/Contact the system administrator/);
  });

  it('still says who paused it and why', () => {
    const s = summarise({ ...healthyForStaff, state: 'fail', pause: { ...healthy.pause, paused } });
    expect(s.text).toBe('Chatbot paused for all families');
    expect(s.rows[1]?.state).toBe('ok');
  });
});
