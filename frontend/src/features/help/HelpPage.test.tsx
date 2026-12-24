import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { clinic, paediatrics } from '@/test/cases-fixtures';
import * as pages from '@/features/parts/own';
import { adminMe, doctorMe, frontDeskMe } from '@/test/fixtures';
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

  it('shows declared results for each programme to an administrator in order', async () => {
    const four = { ...clinic, outcomes: clinic.outcomes.slice(0, 4) };
    server.use(http.get('/api/v2/programmes', () => HttpResponse.json([paediatrics, four])));
    renderApp('/help');
    await screen.findByText('Go to emergency (red)');
    const clinicResults = document.getElementById('clinic-results');
    expect(clinicResults).not.toBeNull();
    const labels = within(clinicResults!)
      .getAllByRole('listitem')
      .map((li) => li.textContent);
    expect(labels).toEqual(four.outcomes.map((o) => `${o.label} (${o.colour})`));
    expect(document.getElementById('paediatrics-results')).toBeInTheDocument();
  });

  it('shows only the programmes the staff member works in', async () => {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/programmes', () => HttpResponse.json([paediatrics, clinic])),
    );
    renderApp('/help');
    await screen.findByText('Paediatrics', { selector: 'b' });
    expect(document.getElementById('paediatrics-results')).toBeInTheDocument();
    expect(document.getElementById('clinic-results')).toBeNull();
  });

  it('shows a result without a told line and keeps results when lessons fail', async () => {
    const load = vi.spyOn(pages, 'ownPages').mockRejectedValue(new Error('Unable to load lessons'));
    try {
      renderApp('/help');
      const result = await screen.findByText('Emergency (red)');
      expect(result).toBeInTheDocument();
      expect(result.parentElement?.querySelector('p')).toBeNull();
      expect(screen.getByText('Sign in and sign out', { selector: 'h2' })).toBeInTheDocument();
    } finally {
      load.mockRestore();
    }
  });

  it('keeps shared lessons free of programme result names', async () => {
    const { STAGES } = await import('./content');
    const text = JSON.stringify(STAGES);
    for (const outcome of [...paediatrics.outcomes, ...clinic.outcomes]) {
      expect(text).not.toContain(outcome.label);
    }
  });
});
