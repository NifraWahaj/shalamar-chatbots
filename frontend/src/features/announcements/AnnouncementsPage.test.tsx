import { screen } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { adminMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const PAEDIATRICS = { id: 'paediatrics', name: 'Paediatrics' };
const SAMPLE = { id: 'sample', name: 'Sample' };

/** The page for someone who may send to these; what it sends is collected in `sent`. */
function open(allFamilies: boolean, programmes: Schemas['RecipientProgramme'][]) {
  const sent: unknown[] = [];
  const recipients: Schemas['Recipients'] = {
    all_families: allFamilies,
    programmes,
  };
  const reach = { ok: true, audience_label: '', total: 5, sent: 3, breakdown: [] };
  server.use(
    http.get('/api/v2/auth/me', () =>
      HttpResponse.json({ ...adminMe, capabilities: { ...adminMe.capabilities, send_announcements: true } }),
    ),
    http.get('/api/v2/announcements', () => HttpResponse.json([])),
    http.get('/api/v2/announcements/recipients', () => HttpResponse.json(recipients)),
    http.post('/api/v2/announcements/preview', () => HttpResponse.json(reach)),
    http.post('/api/v2/announcements', async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json({ ...reach, id: 1 }, { status: 201 });
    }),
  );
  return { sent, ...renderApp('/announcements') };
}

describe('who an announcement is for', () => {
  it('is not asked with one chatbot: every family', async () => {
    const { sent, user } = open(true, [PAEDIATRICS]);
    await user.type(await screen.findByLabelText('Message'), 'Closed on Friday.');
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Send announcement' }));
    expect(await screen.findByText('Send this announcement to all families now?')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Send' }));
    await vi.waitFor(() => expect(sent).toMatchObject([{ audience: 'all', programme: '' }]));
  });

  it('is asked with two, and nothing is sent until it is chosen', async () => {
    const { sent, user } = open(true, [PAEDIATRICS, SAMPLE]);
    await user.type(await screen.findByLabelText('Message'), 'Closed on Friday.');
    await user.click(screen.getByRole('button', { name: 'Send announcement' }));
    expect(await screen.findByText('Choose the recipients.')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'All families' })).not.toBeChecked();
    await user.click(screen.getByRole('radio', { name: 'Families of Sample' }));
    await user.click(screen.getByRole('button', { name: 'Send announcement' }));
    expect(
      await screen.findByText('Send this announcement to the families of Sample now?'),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Send' }));
    await vi.waitFor(() => expect(sent).toMatchObject([{ audience: 'programme', programme: 'sample' }]));
  });

  it('is their own chatbot for someone who works in one of several', async () => {
    open(false, [SAMPLE]);
    expect(await screen.findByText(/Sent to the families of Sample/)).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });
});
