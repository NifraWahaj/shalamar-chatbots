import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { chart, EMERGENCY, HOME_CARE, SEEN_TODAY, summary } from '@/test/cases-fixtures';
import { doctorMe, viewerMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

import { detail, moves } from '../test/fixtures';

const assignment: Schemas['AssignmentView'] = {
  assignment: null,
  can: { take: true, review: false },
};
const medicine: Schemas['MedicineView'] = {
  courses: [],
  can_prescribe: false,
  default_times: { '1': ['09:00'] },
  today: '2025-10-25',
  max_days: 14,
  max_per_day: 1,
  prescriber: 'Dr',
  reaction_told: 'told to stop it',
};

const study: Schemas['StudyView'] = {
  opening: 'he is coughing since yesterday',
  chatbot: SEEN_TODAY,
  doctor: null,
  outcomes: [EMERGENCY, SEEN_TODAY, HOME_CARE],
  hospital: [
    { id: 'admitted', label: 'Admitted' },
    { id: 'sent_home', label: 'Treated and sent home' },
  ],
  can_enter: true,
};

/** One of its cases, in the list. */
const mine = (id: string, extra: Partial<Schemas['CaseSummary']> = {}) =>
  summary(id, { programme: 'paediatrics', case_number: 'P-0001', ...extra });

function serve(cases: Schemas['CaseSummary'][] = [mine('k1', { outcome: SEEN_TODAY })]) {
  const posted: string[] = [];
  const record = (label: string) => () => {
    posted.push(label);
    return HttpResponse.json({ ok: true, sent: null });
  };
  server.use(
    http.get('/api/v2/cases', () => HttpResponse.json(cases)),
    http.get('/api/v2/cases/:id', () => HttpResponse.json(detail)),
    http.post('/api/v2/cases/:id/views', record('viewed')),
    http.post('/api/v2/cases/:id/stop', record('stop')),
    http.get('/api/v2/cases/:id/assignment', () => HttpResponse.json(assignment)),
    http.get('/api/v2/cases/:id/medicine', () => HttpResponse.json(medicine)),
    http.get('/api/v2/cases/:id/study', () => HttpResponse.json(study)),
    http.get('/api/v2/programmes/:programme/chart', () => HttpResponse.json(chart)),
    http.get('/api/v2/cases/:id/move', () => HttpResponse.json(moves)),
    http.get('/api/v2/staff-messages', () =>
      HttpResponse.json([{ id: 'call', label: 'Ask them to call', text: 'Please call Shalamar.' }]),
    ),
  );
  return posted;
}

describe('A Paediatrics case', () => {
  it('adds a tab for each part the case’s own chatbot declares', async () => {
    serve();
    const readings = { programme_name: 'x', title: 'Readings', where: 'case', can_act: false } as const;
    server.use(
      http.get('/api/v2/parts', () =>
        HttpResponse.json([
          { ...readings, programme: 'paediatrics', id: 'readings' },
          { ...readings, programme: 'other', id: 'theirs', title: 'Theirs' },
        ]),
      ),
      http.get('/api/v2/cases/:id/parts/readings', () => HttpResponse.json({})),
    );
    const { user, router } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('tab', { name: 'Readings' }));
    expect(await screen.findByText(/not in this version of the staff pages/)).toBeInTheDocument();
    expect(router.state.location.search).toContain('part=readings');
    expect(screen.queryByRole('tab', { name: 'Theirs' })).toBeNull();
    await user.click(screen.getByRole('tab', { name: 'Case' }));
    expect(await screen.findByRole('tab', { name: 'Path' })).toBeInTheDocument();
  });

  it('opens a case from the list, records the opening once, and shows why', async () => {
    const posted = serve();
    const { user, router } = renderApp('/admin');
    const list = await screen.findByRole('complementary', { name: 'Conversations' });
    await user.click(await within(list).findByRole('button', { name: /H\./ }));
    expect(router.state.location.search).toBe('?id=k1');
    expect(await screen.findByText('Breathing fast')).toBeInTheDocument();
    expect(screen.getByText('yes he coughs')).toBeInTheDocument();
    expect(posted.filter((p) => p === 'viewed')).toHaveLength(1);
  });

  it('a finished case says which rulebook its outcome was decided under', async () => {
    serve();
    renderApp('/admin?id=k1');
    expect(await screen.findByText('· Rules 2.0.0+abcd1234')).toBeInTheDocument();
  });

  it('a link to a case opens it; after stopping, staff choose whether to send a message', async () => {
    const posted = serve();
    let stopped = false;
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/cases', () =>
        HttpResponse.json([
          mine('k1', { outcome: SEEN_TODAY, stopped_at: stopped ? '2025-10-25T11:00:00Z' : null }),
        ]),
      ),
      http.post('/api/v2/cases/:id/stop', () => {
        stopped = true;
        posted.push('stop');
        return HttpResponse.json({ ok: true, sent: null });
      }),
    );
    const { user } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('button', { name: 'Stop chatbot' }));
    // The choice survives the case turning "stopped" (it moved to another part of the header).
    const choice = await screen.findByRole('group', { name: /Chatbot stopped\. The family has been told/ });
    expect(within(choice).getByRole('radio', { name: /Ask them to call/ })).toBeInTheDocument();
    expect(posted).toContain('stop');
  });

  it('shows no stop button to a viewer', async () => {
    serve();
    server.use(
      http.get('/api/v2/auth/me', () =>
        HttpResponse.json({
          ...viewerMe,
        }),
      ),
    );
    renderApp('/admin?id=k1');
    expect(await screen.findByText('Breathing fast')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Stop chatbot' })).not.toBeInTheDocument();
  });

  it('switches to the path, and keeps the tab in the address', async () => {
    serve();
    const { user, router } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('tab', { name: 'Path' }));
    expect(router.state.location.search).toBe('?id=k1&tab=path');
  });

  it('shows the parent’s own words, and a doctor enters their own triage and findings', async () => {
    serve();
    let sent: Schemas['DoctorFindingsIn'] | undefined;
    server.use(
      http.post('/api/v2/cases/:id/study', async ({ request }) => {
        sent = (await request.json()) as Schemas['DoctorFindingsIn'];
        return HttpResponse.json({
          ...study,
          doctor: {
            outcome: HOME_CARE,
            findings: 'Chest clear',
            hospital: null,
            by: 'Dr. A',
            at: '2025-10-31T10:00:00Z',
          },
        });
      }),
    );
    const { user } = renderApp('/admin?id=k1');
    const box = await screen.findByRole('region', { name: 'Clinical assessment' });
    expect(within(box).getByText('he is coughing since yesterday')).toBeInTheDocument();
    expect(within(box).getByText('Not recorded')).toBeInTheDocument();
    await user.click(within(box).getByRole('button', { name: 'Record clinician triage' }));
    await user.click(within(box).getByRole('button', { name: 'Home care' }));
    await user.click(within(box).getByRole('button', { name: 'Treated and sent home' }));
    await user.type(within(box).getByLabelText('Clinical findings'), 'Chest clear');
    await user.click(within(box).getByRole('button', { name: 'Save' }));
    expect(sent).toEqual({ outcome: 'home_care', findings: 'Chest clear', hospital: 'sent_home' });
  });

  it('while a doctor is talking, End chat hands the family back to the chatbot', async () => {
    let ended = false;
    const until = new Date(Date.now() + 10 * 60_000).toISOString();
    serve([mine('k1', { outcome: EMERGENCY, doctor: { by: 'Dr. A', until } })]);
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.delete('/api/v2/cases/:id/doctor-chat', () => {
        ended = true;
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('button', { name: 'End chat' }));
    expect(ended).toBe(true);
  });

  it('offers no End chat when no doctor is talking', async () => {
    serve();
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/admin?id=k1');
    await screen.findByText('Message the family');
    expect(screen.queryByRole('button', { name: 'End chat' })).not.toBeInTheDocument();
  });

  it('a check on the wrong child is moved, and says where it was before', async () => {
    serve();
    let to = '';
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/cases/:id/move', () =>
        HttpResponse.json({
          moves: to ? [{ at: '2025-10-31T10:00:00Z', by: 'dr.a', was: 'Hina', now: 'Sara' }] : [],
          siblings: [{ id: 'c2', name: 'Sara', dob: '' }],
        }),
      ),
      http.post('/api/v2/cases/:id/move', async ({ request }) => {
        to = ((await request.json()) as Schemas['MoveIn']).child_id;
        return HttpResponse.json(moves);
      }),
    );
    const { user } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('button', { name: 'This check is not about Hina?' }));
    await user.click(screen.getByRole('combobox', { name: 'Which child this check belongs to' }));
    await user.click(await screen.findByRole('option', { name: 'Sara' }));
    expect(await screen.findByText(/by dr\.a/)).toHaveTextContent(/Moved from Hina to Sara/);
    expect(to).toBe('c2');
  });
});
