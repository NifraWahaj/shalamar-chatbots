import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { chart, link, shared, summary } from '@/test/cases-fixtures';
import { leadMe } from '@/test/fixtures';
import { chatData, chatMessage, step } from '@/test/factories';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const row = (id: string) => summary(id, { programme: 'sample', case_number: id });

function open(extra: Partial<Schemas['CaseDetail']> = {}, others: Schemas['CaseSummary'][] = []) {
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

  it('adds a medicine within its chatbot’s own limits, and says what a reaction led to', async () => {
    const added = vi.fn();
    const course: Schemas['MedicineCourse'] = {
      id: 'm1',
      text: 'Metformin 500 mg: 1 tablet, once a day',
      status: 'stopped',
      start_date: '2025-10-26',
      end_date: '2025-10-28',
      days: 3,
      times: ['09:00'],
      reminder: 'dose',
      prescribed_by: 'Dr A',
      entered_by: 'Dr A',
      stopped_by: 'reaction reported by the family',
      stopped_at: null,
      given: 1,
      missed: 0,
      daily_all: 0,
      daily_some: 0,
      daily_stopped: 0,
      reaction: 1,
    };
    const view: Schemas['MedicineView'] = {
      courses: [course],
      can_prescribe: true,
      default_times: { '1': ['09:00'], '2': ['09:00', '21:00'] },
      today: '2025-10-25',
      max_days: 4,
      max_per_day: 2,
      prescriber: 'Dr A',
      reaction_told: 'told to eat something sweet',
    };
    server.use(
      http.get('/api/v2/cases/:id/medicine', () => HttpResponse.json(view)),
      http.post('/api/v2/cases/:id/medicine', async ({ request }) => {
        added(await request.json());
        return HttpResponse.json(view, { status: 201 });
      }),
    );
    const { user } = open({ reminders: true });
    const bar = await screen.findByRole('region', { name: 'Medicine follow-up' });
    expect(within(bar).getByText(/told to eat something sweet\. Reminders stopped/)).toBeVisible();
    await user.click(within(bar).getByRole('button', { name: 'Add medicine' }));
    expect(within(bar).getByLabelText('Times a day')).toHaveValue(2);
    expect(within(bar).getByLabelText('Days')).toHaveValue(4);
    await user.type(within(bar).getByLabelText('Medicine'), 'Metformin');
    await user.type(within(bar).getByLabelText('Dose'), '1 tablet');
    await user.click(within(bar).getByRole('button', { name: 'Start follow-up' }));
    await user.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Start follow-up' }),
    );
    expect(added).toHaveBeenCalledExactlyOnceWith({
      course: expect.objectContaining({
        medicine: 'Metformin',
        per_day: 2,
        times: ['09:00', '21:00'],
        days: 4,
      }) as unknown,
    });
  });

  it('lets a doctor choose from its chatbot’s own results, for its study', async () => {
    const saved = vi.fn();
    const soon = { id: 'soon', label: 'Within two days', colour: 'orange' } as const;
    const view: Schemas['StudyView'] = {
      opening: null,
      chatbot: soon,
      doctor: null,
      outcomes: [{ id: 'now', label: 'Go to emergency', colour: 'red' }, soon],
      hospital: [],
      can_enter: true,
    };
    server.use(
      http.get('/api/v2/cases/:id/study', () => HttpResponse.json(view)),
      http.post('/api/v2/cases/:id/study', async ({ request }) => {
        saved(await request.json());
        return HttpResponse.json(view);
      }),
    );
    const { user } = open({ study: true });
    const box = await screen.findByRole('region', { name: 'Clinical assessment' });
    expect(within(box).queryByText('Presenting complaint')).toBeNull();
    await user.click(within(box).getByRole('button', { name: 'Record clinician triage' }));
    expect(within(box).queryByRole('radiogroup', { name: 'Outcome at the hospital' })).toBeNull();
    await user.click(within(box).getByRole('radio', { name: 'Within two days' }));
    await user.click(within(box).getByRole('button', { name: 'Save' }));
    expect(saved).toHaveBeenCalledExactlyOnceWith({ outcome: 'soon', findings: '', hospital: null });
  });

  it('leaves out what its chatbot does not give', async () => {
    open({ reasons: [], rules_version: '', conversation: [] });
    const summary = await screen.findByRole('complementary', { name: 'Summary' });
    expect(within(summary).queryByRole('heading')).toBeNull();
    expect(await screen.findByText('No messages recorded for this conversation.')).toBeInTheDocument();
    expect(screen.queryByText(/Rules/)).toBeNull();
    expect(screen.queryByRole('tab', { name: 'Path' })).toBeNull();
    expect(screen.queryByRole('region', { name: 'Medicine follow-up' })).toBeNull();
    expect(screen.queryByRole('region', { name: 'Clinical assessment' })).toBeNull();
  });

  it('withdraws the family from its menu, only once confirmed', async () => {
    const withdrawn = vi.fn();
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(leadMe)),
      http.post('/api/v2/cases/:id/withdraw', ({ params }) => {
        withdrawn(params.id);
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = open();
    await user.click(await screen.findByRole('button', { name: 'Case actions for S-0001' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Withdraw from study' }));
    expect(withdrawn).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Withdraw' }));
    expect(withdrawn).toHaveBeenCalledWith('S-0001');
  });

  it("opens another of the family's conversations from its menu", async () => {
    const { user, router } = open({}, [row('S-0002')]);
    await user.click(await screen.findByRole('button', { name: 'Case actions for S-0001' }));
    expect(await screen.findByText('1 other conversation')).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: /S-0002/ }));
    expect(router.state.location.search).toContain('S-0002');
  });

  it('shows what the chatbot took from each message, its result, and what never arrived', async () => {
    open({
      about: ['vaccines up to date'],
      told: 'Go to Shalamar emergency now',
      cautious: [
        {
          title: 'Possible blood',
          text: 'Not sure.',
          colour: 'yellow',
          source: 'A book',
          page: null,
          link: null,
        },
      ],
      conversation: [
        chatMessage({
          direction: 'in',
          text: 'two days',
          notes: [{ kind: 'answer', label: 'days', value: '2', quote: '' }],
        }),
        chatMessage({
          direction: 'out',
          kind: 'result',
          data: chatData({ colour: 'red', header: 'Emergency: Zara needs a doctor now.' }),
        }),
        chatMessage({
          direction: 'out',
          kind: 'not_sent',
          text: 'Shalamar (24/7): 042-111-205-205',
          data: chatData({ why: 'WhatsApp error 131026' }),
        }),
      ],
    });
    const chat = await screen.findByRole('log', { name: 'Conversation' });
    expect(within(chat).getByText('days:', { exact: false })).toHaveTextContent('Answer days: 2');
    expect(within(chat).getByText('Emergency: Zara needs a doctor now.')).toBeInTheDocument();
    const lost = within(chat).getByRole('note');
    expect(lost).toHaveTextContent('Not delivered: WhatsApp error 131026');
    expect(lost).toHaveTextContent('Shalamar (24/7): 042-111-205-205');
    const summary = screen.getByRole('complementary', { name: 'Summary' });
    expect(within(summary).getByText('Go to Shalamar emergency now')).toBeInTheDocument();
    expect(within(summary).getByRole('heading', { name: 'Treated as possible' })).toBeInTheDocument();
    expect(within(summary).getByText('Possible blood')).toBeInTheDocument();
    expect(screen.getByText(/vaccines up to date/)).toBeInTheDocument();
  });
});
