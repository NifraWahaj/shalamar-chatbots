import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { staffList } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { refuse, server } from '@/test/server';

const rows = () => screen.getAllByRole('row').slice(1);

describe('Staff Accounts', () => {
  it('lists active accounts first, marks you, and keeps your own role fixed', async () => {
    renderApp('/staff');
    await screen.findByText('Saad Consultant');
    expect(rows().map((r) => within(r).getAllByRole('cell')[0]?.querySelector('b')?.textContent)).toEqual([
      'Ayesha Admin',
      'Fatima Front Desk',
      'Saad Consultant',
      'Bilal Former',
    ]);
    const me = rows()[0]!;
    expect(within(me).getByText('you')).toBeInTheDocument();
    expect(within(me).getByText('Doctor')).toBeInTheDocument();
    expect(within(me).getByText('System Administrator')).toBeInTheDocument();
    // Separation of duties: your own roles are changed by another administrator.
    expect(
      within(me).queryByRole('button', { name: 'Change roles for Ayesha Admin' }),
    ).not.toBeInTheDocument();
    expect(within(me).queryByRole('button', { name: 'Deactivate' })).not.toBeInTheDocument();
    expect(within(rows()[3]!).getByText('Deactivated')).toBeInTheDocument();
    expect(within(rows()[3]!).getByRole('button', { name: 'Reactivate' })).toBeInTheDocument();
  });

  it('adds a staff member: the job title brings its roles, which can be changed', async () => {
    let sent: unknown;
    server.use(
      http.post('/api/v2/staff', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ ...staffList[3]!, id: 'new', name: 'Omar Officer' }, { status: 201 });
      }),
    );
    const { user } = renderApp('/staff');
    await user.type(await screen.findByLabelText('Full name'), 'Omar Officer');
    await user.type(screen.getByLabelText('Username'), 'omar');
    await user.click(screen.getByRole('combobox', { name: 'Job title' }));
    await user.click(await screen.findByRole('option', { name: 'Consultant' }));
    expect(within(screen.getByLabelText('Roles from the job title')).getByText('Doctor')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Adjust roles' }));
    const roles = screen.getByRole('group', { name: 'Roles' });
    expect(within(roles).getByRole('checkbox', { name: 'Doctor' })).toBeChecked();
    await user.click(within(roles).getByRole('checkbox', { name: 'System Administrator' }));
    // No programme is ticked to start: each account is given its own.
    const programme = await screen.findByRole('checkbox', { name: 'Paediatrics' });
    expect(programme).not.toBeChecked();
    await user.click(programme);
    await user.type(screen.getByLabelText('Password'), 'a long password 1');
    await user.click(screen.getByRole('button', { name: 'Add staff member' }));
    expect(await screen.findByText('Added Omar Officer.')).toBeInTheDocument();
    expect(sent).toEqual({
      name: 'Omar Officer',
      username: 'omar',
      roles: ['doctor', 'system_admin'],
      job_title: 'consultant',
      programmes: ['paediatrics'],
      password: 'a long password 1',
    });
    expect(screen.getByLabelText('Full name')).toHaveValue('');
  });

  it('shows the server’s reason when an account cannot be added', async () => {
    server.use(http.post('/api/v2/staff', () => refuse(400, 'This username is already in use.')));
    const { user } = renderApp('/staff');
    await user.type(await screen.findByLabelText('Full name'), 'X');
    await user.click(screen.getByRole('button', { name: 'Add staff member' }));
    expect(await screen.findByText('This username is already in use.')).toBeInTheDocument();
  });

  it('asks before deactivating, and does nothing if cancelled', async () => {
    const patches: unknown[] = [];
    server.use(
      http.patch('/api/v2/staff/:id', async ({ request, params }) => {
        patches.push({ id: params.id, ...((await request.json()) as object) });
        return HttpResponse.json(staffList[3]);
      }),
    );
    const { user } = renderApp('/staff');
    await screen.findByText('Saad Consultant');
    const saad = rows()[2]!;
    await user.click(within(saad).getByRole('button', { name: 'Deactivate' }));
    let confirm = await screen.findByRole('alertdialog', { name: 'Deactivate Saad Consultant?' });
    await user.click(within(confirm).getByRole('button', { name: 'Cancel' }));
    expect(patches).toEqual([]);
    await user.click(within(saad).getByRole('button', { name: 'Deactivate' }));
    confirm = await screen.findByRole('alertdialog', { name: 'Deactivate Saad Consultant?' });
    await user.click(within(confirm).getByRole('button', { name: 'Deactivate' }));
    await vi.waitFor(() => expect(patches).toEqual([{ id: 'd1', active: false }]));
  });

  it('changes someone’s roles in a dialog', async () => {
    const patches: unknown[] = [];
    server.use(
      http.patch('/api/v2/staff/:id', async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json(staffList[3]);
      }),
    );
    const { user } = renderApp('/staff');
    await user.click(
      await screen.findByRole('button', { name: 'Change roles and programmes for Saad Consultant' }),
    );
    const dialog = await screen.findByRole('dialog', { name: 'Roles and programmes for Saad Consultant' });
    await user.click(within(dialog).getByRole('checkbox', { name: 'Viewer' }));
    expect(within(dialog).getByRole('checkbox', { name: 'Paediatrics' })).toBeChecked();
    await user.click(within(dialog).getByRole('button', { name: 'Save roles' }));
    await vi.waitFor(() =>
      expect(patches).toEqual([{ roles: ['doctor', 'viewer'], programmes: ['paediatrics'] }]),
    );
  });

  it('resets a password in a dialog, showing the server’s rule if it is refused', async () => {
    server.use(http.patch('/api/v2/staff/:id', () => refuse(400, 'Use at least 10 characters.')));
    const { user } = renderApp('/staff');
    await screen.findByText('Saad Consultant');
    await user.click(within(rows()[2]!).getByRole('button', { name: 'Reset password' }));
    const dialog = await screen.findByRole('dialog', { name: 'Reset password for Saad Consultant' });
    await user.type(within(dialog).getByLabelText('New password'), 'short');
    await user.click(within(dialog).getByRole('button', { name: 'Set password' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Use at least 10 characters.');
  });
});
