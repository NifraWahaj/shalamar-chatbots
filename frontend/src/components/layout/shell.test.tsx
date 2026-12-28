import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import {
  doctorMe,
  frontDeskMe,
  healthy,
  healthyForStaff,
  leadMe,
  paused,
  systemAdminMe,
  viewerMe,
} from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

describe('the app bar', () => {
  it('gives a doctor who is also an administrator cases, the registry, alerts and Administration', async () => {
    const { user } = renderApp('/staff');
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'Patient Registry' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Staff Accounts' })).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getByRole('button', { name: 'Alerts' })).toBeInTheDocument();
    await user.click(within(nav).getByRole('button', { name: 'Account' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).getByText('Administration')).toBeInTheDocument();
    expect(within(menu).getByRole('menuitem', { name: 'Audit Log' })).toHaveAttribute('href', '/audit');
    expect(within(menu).getByText('Consultant, Paediatrics')).toBeInTheDocument();
    expect(within(menu).getByText('System Administrator')).toBeInTheDocument();
  });

  it('shows a viewer without the registry or alerts', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(viewerMe)));
    const { user } = renderApp('/families');
    expect(
      await screen.findByRole('heading', { name: 'You do not have access to this page' }),
    ).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(within(nav).queryByRole('link', { name: 'Patient Registry' })).not.toBeInTheDocument();
    expect(within(nav).queryByRole('button', { name: /Alerts/ })).not.toBeInTheDocument();
    await user.click(within(nav).getByRole('button', { name: 'Account' }));
    expect(await screen.findByText('Head of Department, Paediatrics')).toBeInTheDocument();
    expect(screen.queryByText('Administration')).not.toBeInTheDocument();
  });

  it('shows an administrator every check, and lets them mark failed messages handled', async () => {
    const failing: Schemas['SystemStatus'] = {
      ...healthy,
      state: 'fail',
      health: {
        ...healthy.health!,
        items: [{ name: 'Message delivery', state: 'fail', detail: '2 messages failed.' }],
      },
    };
    server.use(http.get('/api/v2/system/status', () => HttpResponse.json(failing)));
    let handled = false;
    server.use(
      http.post('/api/v2/system/delivery-handled', () => {
        handled = true;
        return HttpResponse.json(healthy.health);
      }),
    );
    const { user } = renderApp('/staff');
    await user.click(await screen.findByRole('button', { name: 'System status: 1 problem' }));
    const dialog = await screen.findByRole('dialog', { name: /System status/ });
    expect(within(dialog).getByText('2 messages failed.')).toBeInTheDocument();
    expect(within(dialog).getByRole('link', { name: 'Chatbot availability' })).toHaveAttribute(
      'href',
      '/availability',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Mark as handled' }));
    await user.click(await screen.findByRole('button', { name: 'Mark as handled' }));
    await vi.waitFor(() => expect(handled).toBe(true));
  });

  it('tells staff only that something is wrong, without the checks or the pause controls', async () => {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/system/status', () =>
        HttpResponse.json({ ...healthyForStaff, state: 'fail', checks_state: 'fail' }),
      ),
    );
    const { user } = renderApp('/families');
    await user.click(await screen.findByRole('button', { name: 'System status: Something is not working' }));
    const dialog = await screen.findByRole('dialog', { name: /System status/ });
    expect(within(dialog).getByText(/Contact the system administrator/)).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: 'Mark as handled' })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('link', { name: 'Chatbot availability' })).not.toBeInTheDocument();
  });

  it('shows a red banner on every page while the chatbot is paused for everyone', async () => {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/system/status', () =>
        HttpResponse.json({ ...healthyForStaff, state: 'fail', pause: { ...healthy.pause, paused } }),
      ),
    );
    renderApp('/families');
    const banner = await screen.findByRole('region', { name: 'Chatbot paused' });
    expect(banner).toHaveTextContent(
      /paused for all families.*by Ayesha Admin: Planned update or maintenance \(new rules going in\)/,
    );
    // Only administrators are sent to the page that turns it back on.
    expect(within(banner).queryByRole('link')).not.toBeInTheDocument();
  });

  it('lists alerts with a count, and marks one seen', async () => {
    const alerts: Schemas['AlertList'] = {
      unseen: 1,
      alerts: [
        {
          id: 3,
          at: '2025-10-25T09:00:00+00:00',
          kind: 'emergency',
          level: 'urgent',
          title: 'Emergency result: Zainab',
          detail: 'Told to go to Shalamar emergency now.',
          subject: 'c2',
          phone: '',
          family: '•••2223',
          seen_at: null,
          seen_by: '',
          programme: 'paediatrics',
          case: 'k9',
        },
      ],
    };
    let seen: unknown;
    server.use(
      http.get('/api/v2/alerts', () => HttpResponse.json(alerts)),
      http.post('/api/v2/alerts/seen', async ({ request }) => {
        seen = await request.json();
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = renderApp('/staff');
    await user.click(await screen.findByRole('button', { name: 'Alerts, 1 unseen' }));
    expect(await screen.findByRole('link', { name: /Emergency result: Zainab/ })).toHaveAttribute(
      'href',
      '/admin?id=k9',
    );
    await user.click(screen.getByRole('button', { name: 'Seen' }));
    await vi.waitFor(() => expect(seen).toEqual({ id: 3 }));
  });

  it('gives registry staff the number of a family no chatbot is known for', async () => {
    const stranger: Schemas['Alert'] = {
      id: 5,
      at: '2025-10-25T09:00:00+00:00',
      kind: 'send_failed',
      level: 'bad',
      title: 'A WhatsApp message could not be delivered',
      detail: '',
      subject: null,
      family: '•••2223',
      phone: '923001112223',
      seen_at: null,
      seen_by: '',
      programme: '',
      case: null,
    };
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)),
      http.get('/api/v2/alerts', () => HttpResponse.json({ unseen: 1, alerts: [stranger] })),
    );
    const { user } = renderApp('/families');
    await user.click(await screen.findByRole('button', { name: 'Alerts, 1 unseen' }));
    expect(await screen.findByText('Number: 0300 1112223')).toBeInTheDocument();
  });

  it('gives a programme lead the availability page and the Audit Log, and no other administration page', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(leadMe)));
    const { user } = renderApp('/announcements');
    await user.click(await screen.findByRole('button', { name: 'Account' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).getByRole('menuitem', { name: 'Chatbot availability' })).toBeInTheDocument();
    expect(within(menu).getByRole('menuitem', { name: 'Audit Log' })).toBeInTheDocument();
    for (const name of ['Staff Accounts', 'Roles and permissions'])
      expect(within(menu).queryByRole('menuitem', { name })).not.toBeInTheDocument();
  });

  it('shows system alerts to an administrator who cannot open cases, with no link', async () => {
    const left: Schemas['Alert'] = {
      id: 4,
      at: '2025-10-25T09:00:00+00:00',
      kind: 'bot_left_out',
      level: 'bad',
      title: 'The Sample chatbot is switched off',
      detail: 'No result is declared.',
      subject: null,
      phone: '',
      family: '',
      seen_at: null,
      seen_by: '',
      programme: '',
      case: null,
    };
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(systemAdminMe)),
      http.get('/api/v2/alerts', () => HttpResponse.json({ unseen: 1, alerts: [left] })),
    );
    const { user } = renderApp('/staff');
    await user.click(await screen.findByRole('button', { name: 'Alerts, 1 unseen' }));
    expect(await screen.findByText(left.title)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /switched off/ })).not.toBeInTheDocument();
  });

  it('shows the front desk only the Patient Registry', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)));
    renderApp('/families');
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'Patient Registry' })).toBeInTheDocument();
    expect(within(nav).queryByRole('link', { name: 'Triage Cases' })).not.toBeInTheDocument();
  });
});
