import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { doctorMe } from '@/test/fixtures';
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
            case: 'k1',
            family: '•••2223',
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
    expect(screen.getByRole('link', { name: 'Hina' })).toHaveAttribute('href', '/admin?id=k1');
    expect(screen.getByText('Account locked')).toHaveClass('text-destructive');
  });

  it('warns loudly when an entry was changed after the fact', async () => {
    serve({ ok: false, checked: 10, broken_at: 11, at: '2025-10-20T09:00:00+00:00' });
    renderApp('/audit');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /entry #11 .* does not match what was written/,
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

  it('offers the export to administrators only', async () => {
    serve();
    const { user } = renderApp('/audit');
    await user.click(await screen.findByRole('button', { name: /^Export/ }));
    expect(await screen.findByRole('menuitem', { name: 'Audit log (CSV)' })).toBeInTheDocument();
    expect(
      await screen.findByRole('menuitem', { name: 'Case data, de-identified (CSV)' }),
    ).toBeInTheDocument();
  });

  it('offers each chatbot’s own case data, only for those with a study', async () => {
    serve();
    const programme = (id: string, name: string, study: boolean) => ({
      id,
      name,
      case_prefix: id[0]!.toUpperCase(),
      outcomes: [],
      study,
    });
    server.use(
      http.get('/api/v2/programmes', () =>
        HttpResponse.json([programme('one', 'One', true), programme('two', 'Two', false)]),
      ),
    );
    const { user } = renderApp('/audit');
    await user.click(await screen.findByRole('button', { name: /^Export/ }));
    expect(
      await screen.findByRole('menuitem', { name: 'Case data, de-identified: One (CSV)' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: /Two/ })).toBeNull();
  });

  it('a Head of Department reads it without the export', async () => {
    serve();
    server.use(
      http.get('/api/v2/auth/me', () =>
        HttpResponse.json({
          ...doctorMe,
          post: 'hod',
          capabilities: { ...doctorMe.capabilities, read_audit: true },
        }),
      ),
    );
    renderApp('/audit');
    const table = await screen.findByRole('table');
    expect(await within(table).findByText('Account locked')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Export/ })).not.toBeInTheDocument();
  });

  it('is refused to staff without the audit permission', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/audit');
    expect(
      await screen.findByRole('heading', { name: 'This page needs a different role' }),
    ).toBeInTheDocument();
  });
});
