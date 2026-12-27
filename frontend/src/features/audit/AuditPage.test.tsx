import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { adminMe, doctorMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const entry = (id: number, extra: Partial<Schemas['AuditEntry']> = {}): Schemas['AuditEntry'] => ({
  id,
  at: '2025-10-25T09:00:00+00:00',
  action: 'login',
  label: 'Signed in',
  category: 'signin',
  severity: '',
  who: 'Ayesha Admin',
  by: 'staff',
  family: '',
  reference: '',
  child: '',
  case: '',
  detail: '',
  ...extra,
});
const page = (entries: Schemas['AuditEntry'][]): Schemas['AuditPage'] => ({
  entries,
  counts: { staff: 1, other: 2, all: 3 },
  people: ['Ayesha Admin'],
  categories: { signin: 'Sign-ins', problems: 'Problems' },
});

function serve(seal: Schemas['AuditSeal'] = { ok: true, checked: 1234, broken_at: null, at: null }) {
  const asked: URLSearchParams[] = [];
  server.use(
    http.get('/api/v2/audit', ({ request }) => {
      asked.push(new URL(request.url).searchParams);
      return HttpResponse.json(
        page([
          entry(1),
          entry(2, {
            action: 'login_locked',
            label: 'Account locked',
            severity: 'bad',
            child: 'Hina',
            case: 'P-0001',
            family: '•••2223',
            reference: 'Family 3F9A1C20',
          }),
        ]),
      );
    }),
    http.get('/api/v2/audit/verify', () => HttpResponse.json(seal)),
  );
  return asked;
}

describe('Audit Log', () => {
  it('says the log is intact, counts each tab, and links an entry to its case', async () => {
    serve();
    renderApp('/audit');
    expect(await screen.findByText(/Log verified \(1,234 entries\)/)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Staff actions 1/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: /All 3/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Hina' })).toHaveAttribute('href', '/admin?id=P-0001');
    expect(screen.queryByText(/Patient details are hidden/)).not.toBeInTheDocument();
    expect(screen.getByText('Account locked')).toHaveClass('text-destructive');
  });

  it('warns loudly when an entry was changed after the fact', async () => {
    serve({ ok: false, checked: 10, broken_at: 11, at: '2025-10-20T09:00:00+00:00' });
    renderApp('/audit');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /entry #11 .* does not match its original record/,
    );
  });

  it('asks the server for the tab and kind chosen', async () => {
    const asked = serve();
    const { user } = renderApp('/audit');
    await screen.findByText('Account locked');
    await user.click(screen.getByRole('tab', { name: /Families and chatbot/ }));
    await user.click(screen.getByRole('combobox', { name: 'Kind of event' }));
    await user.click(await screen.findByRole('option', { name: 'Problems' }));
    await vi.waitFor(() => {
      const last = asked.at(-1)!;
      expect([last.get('tab'), last.get('category')]).toEqual(['other', 'problems']);
    });
  });

  it('offers the export to an account that may download it', async () => {
    serve();
    renderApp('/audit');
    expect(await screen.findByRole('button', { name: 'Export (CSV)' })).toBeInTheDocument();
  });

  it('is read without the export by an account that may not download it', async () => {
    serve();
    server.use(
      http.get('/api/v2/auth/me', () =>
        HttpResponse.json({
          ...doctorMe,
          capabilities: { ...doctorMe.capabilities, read_audit: true },
        }),
      ),
    );
    renderApp('/audit');
    const table = await screen.findByRole('table');
    expect(await within(table).findByText('Account locked')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Export/ })).not.toBeInTheDocument();
  });

  it('shows the case and family by reference, with no link, when patient details are hidden', async () => {
    serve();
    server.use(
      http.get('/api/v2/audit', () =>
        HttpResponse.json(
          page([
            entry(3, { case: 'P-0001', reference: 'Family 3F9A1C20', detail: 'Patient details hidden' }),
          ]),
        ),
      ),
      http.get('/api/v2/auth/me', () =>
        HttpResponse.json({
          ...adminMe,
          capabilities: { ...adminMe.capabilities, view_cases: false, read_audit_patients: false },
        }),
      ),
    );
    renderApp('/audit');
    expect(await screen.findByText(/Patient details are hidden/)).toBeInTheDocument();
    expect(await screen.findByText('P-0001')).toBeInTheDocument();
    expect(screen.getByText('Family 3F9A1C20')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'P-0001' })).not.toBeInTheDocument();
  });

  it('is refused to staff without the audit permission', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/audit');
    expect(
      await screen.findByRole('heading', { name: 'You do not have access to this page' }),
    ).toBeInTheDocument();
  });
});
