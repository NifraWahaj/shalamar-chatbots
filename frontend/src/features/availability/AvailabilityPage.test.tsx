import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { doctorMe, healthy, paused } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

describe('Chatbot availability', () => {
  it('asks for a reason, then a confirmation, before pausing for everyone', async () => {
    let body: unknown;
    server.use(
      http.post('/api/v2/system/pause', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ ...healthy.pause, paused });
      }),
    );
    const { user } = renderApp('/availability');
    expect(await screen.findByRole('heading', { name: 'Running for all families' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Pause for everyone' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a reason for pausing.');

    await user.click(screen.getByRole('radio', { name: 'Planned update or maintenance' }));
    await user.type(screen.getByLabelText('Note (optional)'), 'new rules going in');
    await user.click(screen.getByRole('button', { name: 'Pause for everyone' }));
    const confirm = await screen.findByRole('alertdialog', { name: 'Pause the chatbot for ALL families?' });
    await user.click(within(confirm).getByRole('button', { name: 'Pause for everyone' }));
    await vi.waitFor(() => expect(body).toEqual({ reason: 'maintenance', note: 'new rules going in' }));
  });

  it('needs a note for Other, and does not ask to confirm without one', async () => {
    const { user } = renderApp('/availability');
    await user.click(await screen.findByRole('radio', { name: 'Other' }));
    expect(screen.getByLabelText('Note (required)')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Pause for everyone' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Say why the chatbot is being paused.');
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('while paused, shows who, why and who wrote, and turns it back on after a confirmation', async () => {
    let resumed = false;
    server.use(
      http.get('/api/v2/system/status', () =>
        HttpResponse.json({ ...healthy, state: 'fail', pause: { ...healthy.pause, paused } }),
      ),
      http.delete('/api/v2/system/pause', () => {
        resumed = true;
        return HttpResponse.json({ ok: true, told: 1 });
      }),
    );
    const { user } = renderApp('/availability');
    expect(await screen.findByRole('heading', { name: 'Paused for all families' })).toBeInTheDocument();
    expect(screen.getByText('Planned update or maintenance (new rules going in)')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Turn back on for everyone' }));
    const confirm = await screen.findByRole('alertdialog', {
      name: 'Turn the chatbot back on for all families?',
    });
    await user.click(within(confirm).getByRole('button', { name: 'Turn back on' }));
    await vi.waitFor(() => expect(resumed).toBe(true));
  });

  it('is for administrators only', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/availability');
    expect(
      await screen.findByRole('heading', { name: 'This page needs a different role' }),
    ).toBeInTheDocument();
  });
});
