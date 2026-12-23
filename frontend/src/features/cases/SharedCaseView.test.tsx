import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { chart, summary } from '@/test/cases-fixtures';
import { chatData, chatMessage, option, step } from '@/test/factories';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const link = '/sources/sample/protocol#page=4';
const shared: Schemas['SharedCase'] = {
  id: 'S-0001',
  programme: 'sample',
  programme_name: 'Sample',
  case_number: 'S-0001',
  state: 'finished',
  outcome: { id: 'go_now', label: 'Go to emergency', colour: 'red' },
  patient: { name: 'Zara Testname', mr: null, who: '•••2223' },
  started_at: '2025-10-25T09:00:00Z',
  last_at: '2025-10-25T09:05:00Z',
  sections: [],
  rules_version: '2026.1',
  reasons: [
    {
      title: 'Three days',
      text: 'Longer than two.',
      colour: 'red',
      source: 'Clinic protocol',
      page: 4,
      link,
    },
    { title: 'By the book', text: '', colour: null, source: 'A book', page: 9, link: null },
  ],
  conversation: [
    chatMessage({
      direction: 'out',
      text: 'How many days?',
      question: 'days',
      data: chatData({ image: 'sample/look.jpg', options: [option('One day', 'd1')] }),
    }),
    chatMessage({ direction: 'in', text: 'Two of them' }),
  ],
  route: null,
  questions: {
    days: {
      question: 'How many days?',
      records: 'how long it has lasted',
      who: '',
      rules: [
        {
          name: 'Seen today',
          outcome: { id: 'today', label: 'Come today', colour: 'yellow' },
          source: 'Clinic protocol',
          page: 4,
          link,
        },
      ],
      documents: [{ name: 'Clinic protocol', pages: [{ page: 4, link }] }],
    },
  },
  checkins: [],
  can_check_in: false,
  staff_messages: [],
  can_stop: false,
  stopped: false,
};

const row = (id: string) => summary(id, { programme: 'sample', case_number: id });

function open(extra: Partial<Schemas['SharedCase']> = {}, others: Schemas['CaseSummary'][] = []) {
  server.use(
    http.get('/api/v2/cases', () => HttpResponse.json([row('S-0001'), ...others])),
    http.get('/api/v2/cases/:id', () => HttpResponse.json({ ...shared, ...extra })),
    http.post('/api/v2/cases/:id/views', () => HttpResponse.json({ ok: true })),
    http.get('/api/v2/cases/:id/assignment', () =>
      HttpResponse.json({ assignment: null, can: { take: true, review: false } }),
    ),
    http.get('/api/v2/programmes/:id/chart', () => HttpResponse.json(chart)),
    http.get('/api/v2/staff-messages', () => HttpResponse.json([])),
  );
  return renderApp('/admin?id=S-0001');
}

describe('A case of any chatbot', () => {
  it('shows the conversation as the family had it, and where a question comes from', async () => {
    const { user } = open();
    const chat = await screen.findByRole('log', { name: 'Conversation' });
    expect(within(chat).getByText('One day')).toBeInTheDocument();
    expect(within(chat).getByRole('img')).toHaveAttribute('src', '/media/sample/look.jpg');
    await user.click(within(chat).getByRole('button', { name: 'Where this question comes from' }));
    expect(await screen.findByText('how long it has lasted')).toBeInTheDocument();
    expect(screen.getByText('Come today')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'p.4' })).toHaveAttribute('href', link);
  });

  it('says why, with the page, and which rules it was answered with', async () => {
    open();
    const why = await screen.findByRole('complementary', { name: 'Summary' });
    expect(within(why).getByRole('link', { name: 'page 4' })).toHaveAttribute('href', link);
    expect(within(why).getByText('A book')).toBeInTheDocument();
    expect(within(why).getAllByRole('link')).toHaveLength(1);
    expect(screen.getByText(/Rules 2026\.1/)).toBeInTheDocument();
  });

  it('draws the path it took, on its own tab', async () => {
    const steps = [step({ sign: 'cough', answer: 'Yes', present: true })];
    const { user, router } = open({ route: { steps, findings: [] } });
    await user.click(await screen.findByRole('tab', { name: 'Path' }));
    expect(await screen.findByText('Cough?')).toBeInTheDocument();
    expect(screen.getByText('Not sure')).toBeInTheDocument();
    expect(router.state.location.search).toContain('tab=path');
  });

  it('shows its check-ins, and sends a waiting one early', async () => {
    const sent = vi.fn();
    server.use(
      http.post('/api/v2/cases/:id/checkin-now', ({ params }) => {
        sent(params.id);
        return HttpResponse.json({ ok: true });
      }),
    );
    const checkin = { sent_at: null, answered_at: null, outcome: null, note: '' };
    const { user } = open({
      can_check_in: true,
      checkins: [
        {
          ...checkin,
          status: 'answered',
          due_at: '2025-10-26T09:00:00Z',
          answered_at: '2025-10-26T10:00:00Z',
          outcome: { id: 'better', label: 'Better', colour: 'green' },
          answers: [{ question: 'Is it better?', answer: 'Yes' }],
        },
        { ...checkin, status: 'scheduled', due_at: '2025-10-28T09:00:00Z', answers: [] },
      ],
    });
    const summary = await screen.findByRole('complementary', { name: 'Summary' });
    for (const words of ['Better', 'Is it better?', 'Due'])
      expect(within(summary).getByText(words)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Check in now' }));
    expect(await screen.findByRole('button', { name: 'Sending…' })).toBeDisabled();
    expect(sent).toHaveBeenCalledExactlyOnceWith('S-0001');
  });

  it('leaves out what its chatbot does not give', async () => {
    open({ reasons: [], rules_version: '', conversation: [] });
    expect(await screen.findByText('No messages recorded for this conversation.')).toBeInTheDocument();
    expect(screen.queryByRole('complementary', { name: 'Summary' })).toBeNull();
    expect(screen.queryByText(/Rules/)).toBeNull();
    expect(screen.queryByRole('tab', { name: 'Path' })).toBeNull();
  });

  it('withdraws the family from its menu, only once confirmed', async () => {
    const withdrawn = vi.fn();
    server.use(
      http.post('/api/v2/cases/:id/withdraw', ({ params }) => {
        withdrawn(params.id);
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = open();
    await user.click(await screen.findByRole('button', { name: 'More for S-0001' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Withdraw from study' }));
    expect(withdrawn).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Withdraw' }));
    expect(withdrawn).toHaveBeenCalledWith('S-0001');
  });

  it("opens another of the family's conversations from its menu", async () => {
    const { user, router } = open({}, [row('S-0002')]);
    await user.click(await screen.findByRole('button', { name: 'More for S-0001' }));
    expect(await screen.findByText('1 other conversation')).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: /S-0002/ }));
    expect(router.state.location.search).toContain('S-0002');
  });
});
