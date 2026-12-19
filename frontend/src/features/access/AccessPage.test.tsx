import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { doctorMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

/** A cut-down set in the shape the server sends (src/shalamar/access_admin.py). */
const view: Schemas['AccessView'] = {
  policy: {
    roles: {
      doctor: { title: 'Doctor', description: 'Treats.', grants: ['view_cases'] },
      front_desk: { title: 'Front desk', description: 'Registers.', grants: [] },
      system_admin: { title: 'System administrator', description: 'Runs it.', grants: ['manage_access'] },
    },
    departments: { paediatrics: 'Paediatrics' },
    job_titles: [],
  },
  permissions: [
    { id: 'view_cases', description: 'Read every conversation.' },
    { id: 'use_registry', description: 'Register families.' },
    { id: 'manage_access', description: 'Change what each role can do.' },
  ],
  version: 0,
  changed_by: '',
  changed_at: null,
  source: 'agreed',
  held: { front_desk: 2 },
};

const preview = (over: Partial<Schemas['AccessPreview']> = {}): Schemas['AccessPreview'] => ({
  valid: true,
  problems: [],
  changes: [
    {
      who: 'Front desk',
      role: 'front_desk',
      status: 'changed',
      gains: ['use_registry'],
      loses: [],
      accounts: 2,
    },
  ],
  ...over,
});

describe('Roles and permissions', () => {
  beforeEach(() => {
    server.use(
      http.get('/api/v2/access', () => HttpResponse.json(view)),
      http.post('/api/v2/access/preview', () => HttpResponse.json(preview())),
    );
  });

  it('changes what a role can do, saved only after a review and a reason', async () => {
    let saved: unknown;
    server.use(
      http.put('/api/v2/access', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json({ ...view, version: 1, source: 'saved' });
      }),
    );
    const { user } = renderApp('/access');
    await user.click(await screen.findByRole('tab', { name: 'Change permissions' }));
    expect(await screen.findByText(/Current version: default configuration/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Front desk/ }));
    expect(screen.getByText('2 active accounts hold this role.')).toBeInTheDocument();

    await user.click(screen.getByRole('checkbox', { name: /Register families/ }));
    const bar = await screen.findByRole('region', { name: 'Unsaved changes' });
    expect(await within(bar).findByText(/1 change not saved yet/)).toBeInTheDocument();
    await user.click(within(bar).getByRole('button', { name: 'Review and save' }));

    const dialog = await screen.findByRole('dialog', { name: 'Save these changes?' });
    expect(within(dialog).getByText('Will be able to: Register families.')).toBeInTheDocument();
    const save = within(dialog).getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason/), 'Front desk registers families');
    await user.click(save);
    await vi.waitFor(() =>
      expect(saved).toMatchObject({
        note: 'Front desk registers families',
        policy: { roles: { front_desk: { grants: ['use_registry'] } } },
      }),
    );
  });

  it('does not let a change be saved that the server says would lock people out', async () => {
    server.use(
      http.post('/api/v2/access/preview', () =>
        HttpResponse.json(preview({ problems: ['You would lose access to this page.'] })),
      ),
    );
    const { user } = renderApp('/access');
    await user.click(await screen.findByRole('tab', { name: 'Change permissions' }));
    await user.click(await screen.findByRole('button', { name: /System administrator/ }));
    await user.click(screen.getByRole('checkbox', { name: /Change what each role can do/ }));
    await user.click(await screen.findByRole('button', { name: 'Review and save' }));
    const dialog = await screen.findByRole('dialog', { name: 'Save these changes?' });
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('You would lose access to this page.');
    await user.type(within(dialog).getByLabelText(/Reason/), 'test');
    expect(within(dialog).getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('is for accounts that may change what each role can do', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/access');
    expect(
      await screen.findByRole('heading', { name: 'This page needs a different role' }),
    ).toBeInTheDocument();
  });

  it('opens on an overview: one table, roles across the top, permissions down the side', async () => {
    renderApp('/access');
    const table = await screen.findByRole('table', { name: 'What each role can do' });
    const desk = within(table).getByRole('columnheader', { name: /Front desk/ });
    expect(desk).toHaveTextContent('2 accounts');
    const row = within(table).getByRole('row', { name: /Read every conversation/ });
    const cells = within(row).getAllByRole('cell');
    expect(
      cells.map((c) => c.textContent || within(c).queryByLabelText('Yes')?.getAttribute('aria-label')),
    ).toEqual(['Yes', 'No', 'No']);
  });

  it('adds a role, saved like any change after the review', async () => {
    let saved: Schemas['AccessPolicyIn'] | undefined;
    server.use(
      http.put('/api/v2/access', async ({ request }) => {
        saved = (await request.json()) as Schemas['AccessPolicyIn'];
        return HttpResponse.json({ ...view, version: 1, source: 'saved' });
      }),
    );
    const { user } = renderApp('/access');
    await user.click(await screen.findByRole('tab', { name: 'Change permissions' }));
    await user.click(await screen.findByRole('button', { name: 'Add a role' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add a role' });
    await user.type(within(dialog).getByLabelText('Name'), 'Doctor');
    expect(within(dialog).getByText('There is already a role with this name.')).toBeInTheDocument();
    await user.clear(within(dialog).getByLabelText('Name'));
    await user.type(within(dialog).getByLabelText('Name'), 'Nurse lead');
    await user.type(within(dialog).getByLabelText('Who it is for'), 'Runs the ward.');
    await user.click(within(dialog).getByRole('checkbox', { name: /Read every conversation/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Add role' }));

    expect(await screen.findByRole('heading', { name: 'Nurse lead' })).toBeInTheDocument();
    const bar = await screen.findByRole('region', { name: 'Unsaved changes' });
    expect(await within(bar).findByText(/1 change not saved yet/)).toBeInTheDocument();
    await user.click(within(bar).getByRole('button', { name: 'Review and save' }));
    const review = await screen.findByRole('dialog', { name: 'Save these changes?' });
    await user.type(within(review).getByLabelText(/Reason/), 'A role for the ward lead');
    await user.click(within(review).getByRole('button', { name: 'Save' }));
    await vi.waitFor(() =>
      expect(saved?.policy.roles.nurse_lead).toEqual({
        title: 'Nurse lead',
        description: 'Runs the ward.',
        grants: ['view_cases'],
      }),
    );
  });
});
