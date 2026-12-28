import type { Schemas } from '@/api/client';
import { healthy, healthyForStaff, paused } from '@/test/fixtures';

import { CHATBOT_ROW, CHATBOTS_ROW, OTHER_ROW, summarise } from './summary';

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

  const ten = (states: Record<string, Partial<Schemas['ChatbotState']>>): Schemas['SystemStatus'] => ({
    ...healthy,
    state: Object.keys(states).length ? 'fail' : 'ok',
    chatbots: Array.from({ length: 10 }, (_, i) => ({
      programme: `p${i}`,
      name: `Bot ${i}`,
      state: 'working' as const,
      detail: '',
      since: null,
      ...states[`p${i}`],
    })),
  });

  it('gives ten working chatbots one line', () => {
    const s = summarise(ten({}));
    expect(s.text).toBe('All systems working');
    expect(s.rows[0]).toEqual({ name: CHATBOTS_ROW, state: 'ok', detail: 'All 10 chatbots working.' });
    expect(s.rows).toHaveLength(1 + healthy.health!.items.length);
  });

  it('lists only the chatbots that are not working, the same problem together', () => {
    const down = { state: 'problem' as const, detail: 'Did not start.', since: null };
    const slow = { state: 'problem' as const, detail: 'Could not answer.', since: '2025-10-25T08:00:00Z' };
    const s = summarise(ten({ p1: down, p2: down, p7: slow }));
    expect(s.text).toBe('Not working: 3 chatbots');
    expect(s.rows.slice(0, 3)).toEqual([
      { name: CHATBOTS_ROW, state: 'fail', detail: '7 of 10 chatbots working.' },
      { name: 'Bot 1, Bot 2', state: 'fail', detail: 'Did not start.' },
      { name: 'Bot 7', state: 'fail', detail: expect.stringMatching(/^Could not answer\. Since /) as string },
    ]);
  });

  it('names a chatbot paused on its own', () => {
    const base = ten({ p0: { state: 'paused' } });
    const chatbots = base.chatbots.map((c, i) => ({ ...c, paused: i ? null : paused }));
    const s = summarise({ ...base, pause: { ...healthy.pause, chatbots } });
    expect(s.text).toBe('Paused: Bot 0');
    expect(s.rows[0]).toMatchObject({ state: 'fail', detail: '9 of 10 chatbots working.' });
    expect(s.rows[1]).toMatchObject({ name: 'Bot 0', state: 'fail' });
    expect(s.rows[1]?.detail).toMatch(/^Paused since .* by Ayesha Admin: .* 1 family has written since/);
  });
});

describe('summarise, for everyone else', () => {
  it('shows only the chatbot and the rest of the system, no checks', () => {
    const s = summarise(healthyForStaff);
    expect(s).toMatchObject({ state: 'ok', text: 'All systems working' });
    expect(s.rows.map((r) => r.name)).toEqual([CHATBOT_ROW, OTHER_ROW]);
  });

  it('says something is wrong without saying what', () => {
    const s = summarise({ ...healthyForStaff, state: 'fail', checks_state: 'fail' });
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
