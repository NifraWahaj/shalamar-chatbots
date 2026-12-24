import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { doctorMe, healthy, leadMe, paused } from '@/test/fixtures';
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
    await vi.waitFor(() =>
      expect(body).toEqual({ reason: 'maintenance', note: 'new rules going in', programme: '' }),
    );
    expect(screen.queryByRole('group', { name: 'Which chatbot' })).not.toBeInTheDocument();
  });

  it('offers a programme lead only the chatbots they work in', async () => {
    let body: unknown;
    const chatbots = [
      { programme: 'one', name: 'One', paused: null },
      { programme: 'two', name: 'Two', paused },
    ];
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json({ ...leadMe, programmes: ['one'] })),
      http.get('/api/v2/system/status', () =>
        HttpResponse.json({ ...healthy, pause: { ...healthy.pause, chatbots } }),
      ),
      http.post('/api/v2/system/pause', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(healthy.pause);
      }),
    );
    const { user } = renderApp('/availability');
    await user.click(await screen.findByRole('radio', { name: 'Planned update or maintenance' }));
    expect(screen.queryByRole('radio', { name: 'All chatbots' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Two/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Pause One for everyone' }));
    const confirm = await screen.findByRole('alertdialog');
    await user.click(within(confirm).getByRole('button', { name: 'Pause One' }));
    await vi.waitFor(() => expect(body).toMatchObject({ programme: 'one' }));
  });

  it('a pause of every chatbot is ended only by staff who work in every one', async () => {
    const two = [
      { programme: 'paediatrics', name: 'Paediatrics', paused: null },
      { programme: 'two', name: 'Two', paused: null },
    ];
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(leadMe)),
      http.get('/api/v2/system/status', () =>
        HttpResponse.json({ ...healthy, pause: { ...healthy.pause, chatbots: two, paused } }),
      ),
    );
    renderApp('/availability');
    expect(
      await screen.findByText('Only staff who work in every chatbot can turn them all back on.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Turn back on/ })).not.toBeInTheDocument();
  });

  it('with several chatbots, pauses one and shows it while the others run', async () => {
    let body: unknown;
    let resumed: string | null = null;
    const two = (one: Schemas['Paused'] | null) => ({
      ...healthy,
      state: one ? 'fail' : 'ok',
      pause: {
        ...healthy.pause,
        chatbots: [
          { programme: 'one', name: 'One', paused: one },
          { programme: 'two', name: 'Two', paused: null },
        ],
      },
    });
    let status = two(null);
    server.use(
      http.get('/api/v2/system/status', () => HttpResponse.json(status)),
      http.post('/api/v2/system/pause', async ({ request }) => {
        body = await request.json();
        status = two(paused);
        return HttpResponse.json(status.pause);
      }),
      http.delete('/api/v2/system/pause', ({ request }) => {
        resumed = new URL(request.url).searchParams.get('programme');
        return HttpResponse.json({ ok: true, told: 1 });
      }),
    );
    const { user } = renderApp('/availability');
    const which = await screen.findByRole('group', { name: 'Which chatbot' });
    expect(within(which).getByRole('radio', { name: 'All chatbots' })).toBeChecked();
    await user.click(within(which).getByRole('radio', { name: 'One' }));
    await user.click(screen.getByRole('radio', { name: 'Planned update or maintenance' }));
    await user.click(screen.getByRole('button', { name: 'Pause One for everyone' }));
    const confirm = await screen.findByRole('alertdialog', {
      name: 'Pause the One chatbot for ALL families?',
    });
    await user.click(within(confirm).getByRole('button', { name: 'Pause One' }));
    await vi.waitFor(() => expect(body).toEqual({ reason: 'maintenance', note: '', programme: 'one' }));

    expect(await screen.findByRole('heading', { name: 'One: paused for all families' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Running for all families: Two' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Chatbot paused' })).toHaveTextContent(
      'The One chatbot is paused for all families',
    );
    expect(screen.queryByRole('radio', { name: 'One' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Turn One back on' }));
    const back = await screen.findByRole('alertdialog', {
      name: 'Turn the One chatbot back on for all families?',
    });
    await user.click(within(back).getByRole('button', { name: 'Turn back on' }));
    await vi.waitFor(() => expect(resumed).toBe('one'));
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
