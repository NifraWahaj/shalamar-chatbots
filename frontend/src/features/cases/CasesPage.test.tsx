import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { EMERGENCY, HOME_CARE, SEEN_TODAY, shared, summary } from '@/test/cases-fixtures';
import { doctorMe, leadMe, viewerMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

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

/** The case page of any chatbot, one with everything it can offer. */
const detail: Schemas['CaseDetail'] = {
  ...shared,
  id: 'k1',
  route: { steps: [], findings: [] },
  can_stop: true,
  study: true,
  staff_messages: [{ id: 'call', label: 'Ask them to call', text: 'Please call Shalamar.' }],
};

function serve(cases: Schemas['CaseSummary'][] = [summary('k1', { outcome: SEEN_TODAY })]) {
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
    http.get('/api/v2/staff-messages', () =>
      HttpResponse.json([{ id: 'call', label: 'Ask them to call', text: 'Please call Shalamar.' }]),
    ),
  );
  return posted;
}

describe('Triage Cases', () => {
  it('says whose cases are missing, never that there are none', async () => {
    serve([]);
    server.use(http.get('/api/v2/programmes/without-cases', () => HttpResponse.json(['Sample'])));
    renderApp('/admin');
    expect(await screen.findByRole('alert')).toHaveTextContent(/Cases missing from this page: Sample/);
  });

  it('offers a programme lead the case data of each of their chatbots with a study, and nobody else', async () => {
    serve();
    const programme = (id: string, name: string, study: boolean) => ({
      id,
      name,
      case_prefix: id[0]!.toUpperCase(),
      outcomes: [],
      study,
    });
    const all = [
      programme('one', 'One', true),
      programme('two', 'Two', false),
      programme('three', 'Three', true),
    ];
    server.use(
      http.get('/api/v2/programmes', () => HttpResponse.json(all)),
      http.get('/api/v2/auth/me', () => HttpResponse.json({ ...leadMe, programmes: ['one', 'two'] })),
    );
    const { user, unmount } = renderApp('/admin');
    await user.click(await screen.findByRole('button', { name: 'Study data' }));
    expect((await screen.findAllByRole('menuitem')).map((i) => i.textContent)).toEqual([
      'One: case data, de-identified (CSV)',
    ]);
    unmount();

    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json({ ...doctorMe, programmes: ['one', 'two'] })),
    );
    renderApp('/admin');
    await screen.findByRole('heading', { name: 'Conversations' });
    expect(screen.queryByRole('button', { name: 'Study data' })).not.toBeInTheDocument();
  });

  it('adds a tab for each part the case’s own chatbot declares', async () => {
    serve();
    const readings = { programme_name: 'x', title: 'Readings', where: 'case', can_act: false } as const;
    server.use(
      http.get('/api/v2/parts', () =>
        HttpResponse.json([
          { ...readings, programme: 'sample', id: 'readings' },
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

  it('opens on what needs looking at, greeting by first name', async () => {
    serve();
    renderApp('/admin');
    expect(await screen.findByRole('heading', { name: /, Ayesha$/ })).toBeInTheDocument();
    expect(screen.getByText('Conversations today')).toBeInTheDocument();
  });

  it('opens a case from the list, records the opening once, and shows why', async () => {
    const posted = serve();
    const { user, router } = renderApp('/admin');
    const list = await screen.findByRole('complementary', { name: 'Conversations' });
    await user.click(await within(list).findByRole('button', { name: /H\./ }));
    expect(router.state.location.search).toBe('?id=k1');
    expect(await screen.findByText('Three days')).toBeInTheDocument();
    expect(screen.getByText('Two of them')).toBeInTheDocument();
    expect(posted.filter((p) => p === 'viewed')).toHaveLength(1);
  });

  it('by family, a row opens the conversation whose outcome it shows, not just the newest', async () => {
    // One family, two children: the newest conversation is Zain's (home care); a search for
    // Hina's initials shows the family by Hina's emergency, and the click must open that one.
    serve([
      summary('k2', { patient: 'Zain', subject: 'c2', outcome: HOME_CARE, last_at: '2025-10-25T11:00:00Z' }),
      summary('k1', { outcome: EMERGENCY, last_at: '2025-10-25T09:00:00Z' }),
    ]);
    const { user, router } = renderApp('/admin');
    const list = await screen.findByRole('complementary', { name: 'Conversations' });
    await user.type(await within(list).findByRole('searchbox', { name: 'Search conversations' }), 'H.');
    await user.click(await within(list).findByRole('button', { name: /H\./ }));
    expect(router.state.location.search).toBe('?id=k1');
  });

  it('a finished case says which rulebook its outcome was decided under', async () => {
    serve();
    renderApp('/admin?id=k1');
    expect(await screen.findByText(/Rules 2026\.1/)).toBeInTheDocument();
  });

  it('offers "Would differ today" to doctors, and shows what today’s rules would say', async () => {
    serve([summary('k1', { outcome: SEEN_TODAY, differs_today: EMERGENCY })]);
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    const { user } = renderApp('/admin');
    const list = await screen.findByRole('complementary', { name: 'Conversations' });
    await user.click(await within(list).findByRole('button', { name: /Filters/ }));
    await user.click(within(list).getByRole('combobox', { name: 'Status' }));
    await user.click(await screen.findByRole('option', { name: 'Would differ today' }));
    expect(await within(list).findByText(/Today's rules: Emergency/)).toBeInTheDocument();
  });

  it('does not offer "Would differ today" to a viewer', async () => {
    serve();
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(viewerMe)));
    const { user } = renderApp('/admin');
    const list = await screen.findByRole('complementary', { name: 'Conversations' });
    await user.click(await within(list).findByRole('button', { name: /Filters/ }));
    await user.click(within(list).getByRole('combobox', { name: 'Status' }));
    expect(screen.queryByRole('option', { name: 'Would differ today' })).not.toBeInTheDocument();
  });

  it('a link to a case opens it; after stopping, staff choose whether to send a message', async () => {
    const posted = serve();
    let stopped = false;
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/cases', () =>
        HttpResponse.json([
          summary('k1', { outcome: SEEN_TODAY, stopped_at: stopped ? '2025-10-25T11:00:00Z' : null }),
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

  it('asks which chatbot to stop when the family uses two', async () => {
    serve();
    const sent: unknown[] = [];
    let stopped = false;
    const theirs = () => [
      { programme: summary('k1', {}).programme, name: 'Mine', stopped },
      { programme: 'other', name: 'Other', stopped },
    ];
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/cases', () =>
        HttpResponse.json([
          summary('k1', { outcome: SEEN_TODAY, stopped_at: stopped ? '2025-10-25T11:00:00Z' : null }),
        ]),
      ),
      http.get('/api/v2/cases/:id/chatbots', () => HttpResponse.json(theirs())),
      http.post('/api/v2/cases/:id/stop', async ({ request }) => {
        sent.push(['stop', await request.json()]);
        stopped = true;
        return HttpResponse.json({ ok: true, sent: null });
      }),
      http.post('/api/v2/cases/:id/resume', async ({ request }) => {
        sent.push(['resume', await request.json()]);
        stopped = false;
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = renderApp('/admin?id=k1');
    const button = () => screen.getByRole('button', { name: 'Stop chatbot' });
    await vi.waitFor(() => expect(button()).toHaveAttribute('aria-haspopup', 'menu'));
    await user.click(button());
    expect(await screen.findByRole('menuitem', { name: 'Stop Mine only' })).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: 'Stop all (Mine, Other)' }));
    const choice = await screen.findByRole('group', {
      name: /^Stopped: Mine, Other\. The family has been told/,
    });
    await user.click(within(choice).getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText(/^Mine chatbot stopped by staff/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Resume' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Resume Mine only' }));
    await vi.waitFor(() =>
      expect(sent).toEqual([
        ['stop', { every: true }],
        ['resume', { every: false }],
      ]),
    );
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
    expect(await screen.findByText('Three days')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Stop chatbot' })).not.toBeInTheDocument();
  });

  it('switches to the path, and keeps the tab in the address', async () => {
    serve();
    const { user, router } = renderApp('/admin?id=k1');
    await user.click(await screen.findByRole('tab', { name: 'Path' }));
    expect(router.state.location.search).toBe('?id=k1&tab=path');
  });

  it('filters to cases that need attention from the home screen', async () => {
    serve([
      summary('k1', { outcome: HOME_CARE }),
      summary('k2', { family: 'fam-2', patient: 'Zain', attention: 'Check-in: phone the family' }),
    ]);
    const { user } = renderApp('/admin');
    await user.click(await screen.findByRole('button', { name: /Need attention/ }));
    const list = screen.getByRole('complementary', { name: 'Conversations' });
    expect(within(list).getByRole('button', { name: /Zain/ })).toBeInTheDocument();
    expect(within(list).queryByRole('button', { name: /H\./ })).not.toBeInTheDocument();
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
    await user.click(within(box).getByRole('radio', { name: 'Home care' }));
    await user.click(within(box).getByRole('radio', { name: 'Treated and sent home' }));
    await user.type(within(box).getByLabelText('Clinical findings'), 'Chest clear');
    await user.click(within(box).getByRole('button', { name: 'Save' }));
    expect(sent).toEqual({ outcome: 'home_care', findings: 'Chest clear', hospital: 'sent_home' });
  });

  it('while a doctor is talking, End chat hands the family back to the chatbot', async () => {
    let ended = false;
    const until = new Date(Date.now() + 10 * 60_000).toISOString();
    serve([summary('k1', { outcome: EMERGENCY, doctor: { by: 'Dr. A', until } })]);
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

  it('does not offer the doctor’s triage to someone who cannot enter it', async () => {
    serve();
    server.use(http.get('/api/v2/cases/:id/study', () => HttpResponse.json({ ...study, can_enter: false })));
    renderApp('/admin?id=k1');
    const box = await screen.findByRole('region', { name: 'Clinical assessment' });
    expect(within(box).queryByRole('button', { name: 'Record clinician triage' })).not.toBeInTheDocument();
  });
});
