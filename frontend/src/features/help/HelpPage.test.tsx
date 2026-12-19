import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { adminMe, frontDeskMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

describe('Help', () => {
  it('shows each account the lessons for what it can do', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)));
    renderApp('/help');
    const topics = await screen.findByRole('navigation', { name: 'Help topics' });
    expect(within(topics).getByRole('link', { name: 'Register a family' })).toBeInTheDocument();
    expect(within(topics).getByRole('link', { name: 'Sign in and sign out' })).toBeInTheDocument();
    expect(within(topics).queryByRole('link', { name: 'Act on a case' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Mark as read|Check answers/ })).toBeNull();
  });

  it('the ? in the bar opens the help for the page you are on', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)));
    renderApp('/families');
    expect(await screen.findByRole('link', { name: 'Help for this page' })).toHaveAttribute(
      'href',
      '/help#register-family',
    );
  });

  it('the old address still opens Help', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(adminMe)));
    renderApp('/training');
    expect(await screen.findByRole('navigation', { name: 'Help topics' })).toBeInTheDocument();
  });
});
