import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import type { Schemas } from '@/api/client';
import { viewerMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const assessorMe: Schemas['Me'] = {
  ...viewerMe,
  roles: ['study_assessor'],
  role_titles: ['Study Assessor'],
  capabilities: { ...viewerMe.capabilities, view_cases: false, record_findings: true },
};
const FORM: Schemas['AssessForm'] = {
  programme: 'paediatrics',
  name: 'Paediatrics',
  outcomes: [
    { id: 'emergency', label: 'Emergency', colour: 'red' },
    { id: 'home_care', label: 'Home care', colour: 'green' },
  ],
  hospital: [{ id: 'sent_home', label: 'Treated and sent home' }],
};
const ALI: Schemas['AssessChild'] = {
  case_number: 'P-0412',
  programme: 'paediatrics',
  programme_name: 'Paediatrics',
  patient: 'Ali Khan',
  age: '18 mo',
  who: '•••4567',
  relation: 'Mother',
  started_at: '2026-12-31T10:42:00Z',
  recorded: null,
};

describe('Clinician Assessment', () => {
  function serve(found: Schemas['AssessChild'][], sent: unknown[] = []) {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(assessorMe)),
      http.get('/api/v2/assess/forms', () => HttpResponse.json([FORM])),
      http.get('/api/v2/assess', ({ request }) => {
        const q = new URL(request.url).searchParams.get('q') ?? '';
        return HttpResponse.json({ found: q ? found.slice(0, 1) : found, today: !q });
      }),
      http.post('/api/v2/assess/:id', async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json({ ok: true, case_number: 'P-0412' });
      }),
    );
  }

  it('lists today’s pending patients and records an assessment, never showing the chatbot’s', async () => {
    const sent: unknown[] = [];
    const recordedByOther = {
      by: 'Dr. B',
      at: '2026-12-31T11:00:00Z',
      mine: false,
      outcome: null,
      findings: '',
      hospital: null,
    };
    serve([ALI, { ...ALI, case_number: 'P-0413', patient: 'Sara', recorded: recordedByOther }], sent);
    const { user } = renderApp('/');
    const table = await screen.findByRole('table', { name: 'Patients' });
    expect(within(table).getByText('Ali Khan')).toBeInTheDocument();
    expect(within(table).queryByText('Sara')).toBeNull();
    expect(screen.getByRole('tab', { name: 'Pending (1)' })).toHaveAttribute('aria-selected', 'true');
    await user.click(within(table).getByRole('button', { name: 'Record assessment' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Home care' }));
    await user.type(within(dialog).getByLabelText('Clinical findings'), 'Chest clear');
    await user.click(within(dialog).getByRole('button', { name: 'Save assessment' }));
    expect(sent).toEqual([{ outcome: 'home_care', findings: 'Chest clear', hospital: null }]);
    expect(screen.queryByRole('link', { name: 'Triage Cases' })).toBeNull();
  });

  it('lets a doctor edit only the assessments they recorded', async () => {
    const mine = {
      by: 'Dr. A',
      at: '2026-12-31T11:00:00Z',
      mine: true,
      outcome: 'emergency',
      findings: 'Lethargic',
      hospital: null,
    };
    const theirs = { ...mine, by: 'Dr. B', mine: false, outcome: null, findings: '' };
    serve([
      { ...ALI, recorded: mine },
      { ...ALI, case_number: 'P-0413', patient: 'Sara', recorded: theirs },
    ]);
    const { user } = renderApp('/assess');
    await user.click(await screen.findByRole('tab', { name: 'Recorded (2)' }));
    const table = screen.getByRole('table', { name: 'Patients' });
    expect(within(table).getAllByRole('button', { name: 'Edit' })).toHaveLength(1);
    await user.click(within(table).getByRole('button', { name: 'Edit' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('button', { name: 'Emergency' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(dialog).getByLabelText('Clinical findings')).toHaveValue('Lethargic');
  });

  it('searches beyond today', async () => {
    serve([ALI]);
    const { user } = renderApp('/assess');
    await user.type(await screen.findByLabelText('Search patients'), '412');
    await user.keyboard('{Enter}');
    expect(await screen.findByText('Search results for “412”')).toBeInTheDocument();
  });
});
