import { screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { doctorMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { refuse, server } from '@/test/server';

const signedOut = () => server.use(http.get('/api/v2/auth/me', () => refuse(401, 'Please sign in again.')));

describe('signing in', () => {
  it('sends a signed-out visitor to sign in, remembering the page', async () => {
    signedOut();
    const { router } = renderApp('/staff?x=1');
    expect(await screen.findByRole('heading', { name: 'Shalamar Triage' })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/login');
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent('/staff?x=1')}`);
  });

  it('shows the server’s one vague message for a wrong password, and stays put', async () => {
    signedOut();
    server.use(http.post('/api/v2/auth/login', () => refuse(401, 'Wrong username or password.')));
    const { user } = renderApp('/login');
    await user.type(await screen.findByLabelText('Username'), 'saad');
    await user.type(screen.getByLabelText('Password'), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.');
  });

  it('signs in and goes back to the page asked for', async () => {
    signedOut();
    let sent: unknown;
    server.use(
      http.post('/api/v2/auth/login', async ({ request }) => {
        sent = await request.json();
        server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
        return HttpResponse.json(doctorMe);
      }),
    );
    const { user, router } = renderApp('/login?next=/families');
    await user.type(await screen.findByLabelText('Username'), 'saad');
    await user.type(screen.getByLabelText('Password'), 'a long password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/families'));
    expect(sent).toEqual({ username: 'saad', password: 'a long password' });
  });

  it('opens the portal on Triage Cases', async () => {
    signedOut();
    let signedIn = false;
    server.use(
      http.post('/api/v2/auth/login', () => {
        signedIn = true;
        server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
        return HttpResponse.json(doctorMe);
      }),
    );
    const { user, router } = renderApp('/');
    await user.type(await screen.findByLabelText('Username'), 'saad');
    await user.type(screen.getByLabelText('Password'), 'a long password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/admin'));
    expect(signedIn).toBe(true);
  });

  it('shows and hides the password', async () => {
    signedOut();
    const { user } = renderApp('/login');
    const password = await screen.findByLabelText('Password');
    expect(password).toHaveAttribute('type', 'password');
    await user.click(screen.getByRole('button', { name: 'Show password' }));
    expect(password).toHaveAttribute('type', 'text');
  });

  it('a session that ends mid-page goes back to sign in', async () => {
    const { router } = renderApp('/staff');
    expect(await screen.findByRole('heading', { name: 'Staff Accounts' })).toBeInTheDocument();
    server.use(
      http.get('/api/v2/auth/me', () => refuse(401, 'Please sign in again.')),
      http.get('/api/v2/staff', () => refuse(401, 'Please sign in again.')),
    );
    server.use(http.get('/api/v2/cases', () => refuse(401, 'Please sign in again.')));
    await router.navigate('/admin');
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'));
  });
});

describe('who may open what', () => {
  it('tells a staff member that Staff Accounts needs a different role', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)));
    renderApp('/staff');
    expect(
      await screen.findByRole('heading', { name: 'You do not have access to this page' }),
    ).toBeInTheDocument();
    expect(screen.getByText('You are signed in as Saad Consultant (Doctor).')).toBeInTheDocument();
  });
});
