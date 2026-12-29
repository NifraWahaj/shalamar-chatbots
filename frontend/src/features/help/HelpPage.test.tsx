import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import { clinic, sample } from '@/test/cases-fixtures';
import * as pages from '@/features/parts/own';
import { adminMe, doctorMe, frontDeskMe } from '@/test/fixtures';
import { ADMIN_LINKS, MAIN_LINKS, MORE_LINKS } from '@/components/layout/links';
import type { Lesson } from '@/features/help/content';
import { NO_LESSON, PAGE_HELP, STAGES } from '@/features/help/content';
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
    server.use(http.get('/api/v2/programmes', () => HttpResponse.json([sample, four])));
    renderApp('/help');
    await screen.findByText('Go to emergency (red)');
    const clinicResults = document.getElementById('clinic-results');
    expect(clinicResults).not.toBeNull();
    const labels = within(clinicResults!)
      .getAllByRole('listitem')
      .map((li) => li.textContent);
    expect(labels).toEqual(four.outcomes.map((o) => `${o.label} (${o.colour})`));
    expect(document.getElementById('sample-results')).toBeInTheDocument();
  });

  it('shows only the programmes the staff member works in', async () => {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(doctorMe)),
      http.get('/api/v2/programmes', () => HttpResponse.json([sample, clinic])),
    );
    renderApp('/help');
    const topics = await screen.findByRole('navigation', { name: 'Help topics' });
    await within(topics).findByText('Sample', { selector: 'b' });
    expect(document.getElementById('sample-results')).toBeInTheDocument();
    expect(document.getElementById('clinic-results')).toBeNull();
  });

  it('shows a result without a told line and keeps results when lessons fail', async () => {
    const load = vi.spyOn(pages, 'ownPages').mockRejectedValue(new Error('Unable to load lessons'));
    try {
      renderApp('/help');
      const result = await screen.findByText('Emergency (red)');
      expect(result).toBeInTheDocument();
      expect(result.parentElement?.querySelector('p')).toBeNull();
      expect(screen.getByText('Sign in and sign out', { selector: 'h3' })).toBeInTheDocument();
    } finally {
      load.mockRestore();
    }
  });

  it('keeps shared lessons free of programme result names', async () => {
    const { STAGES } = await import('./content');
    const text = JSON.stringify(STAGES);
    for (const outcome of [...sample.outcomes, ...clinic.outcomes]) {
      expect(text).not.toContain(outcome.label);
    }
  });

  it('shows Watch only for a lesson whose video has been added', async () => {
    server.use(
      http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)),
      http.head('/help-videos/register-family.mp4', () => new HttpResponse(null, { status: 200 })),
    );
    renderApp('/help');
    const lesson = await screen.findByText('Register a family', { selector: 'h3' });
    expect(await within(lesson.parentElement!).findByRole('button', { name: 'Watch' })).toBeInTheDocument();
    const codes = screen.getByText('Give each person their code', { selector: 'h3' }).parentElement!;
    expect(within(codes).queryByRole('button', { name: 'Watch' })).toBeNull();
  });

  it('shows who you are and your roles from your account', async () => {
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)));
    renderApp('/help');
    const card = (await screen.findByText('Your access', { selector: '[data-slot=card-title]' })).closest(
      '[data-slot=card]',
    ) as HTMLElement;
    expect(within(card).getByText(frontDeskMe.role_titles.join(', '))).toBeInTheDocument();
  });
});

/** Every lesson: the shared ones and each chatbot's (frontend/src/bots/<programme>/help.ts). */
const ALL_LESSONS: Lesson[] = [
  ...STAGES.flatMap((s) => s.lessons),
  ...Object.values(import.meta.glob<{ lessons: Lesson[] }>('/src/bots/*/help.ts', { eager: true })).flatMap(
    (m) => m.lessons,
  ),
];

/** Help kept in step with the code: these fail when a permission or a page is added without Help. */
describe('Help covers the portal', () => {
  it('has a lesson for every permission', () => {
    const source = readFileSync(resolve(process.cwd(), '../src/shalamar/permissions.py'), 'utf8');
    const block = source.slice(
      source.indexOf('PERMISSIONS: dict'),
      source.indexOf('\n}\n', source.indexOf('PERMISSIONS: dict')),
    );
    const permissions = [...block.matchAll(/^ {4}"([a-z_]+)": Permission\(/gm)].map((m) => m[1]);
    expect(permissions.length).toBeGreaterThan(10);
    const taught = new Set<string>([...ALL_LESSONS.flatMap((l) => l.needs), ...NO_LESSON]);
    // A new permission: add it to the `needs` of the lesson that teaches it, or write one.
    expect(permissions.filter((p) => p && !taught.has(p))).toEqual([]);
  });

  it('opens a lesson from every portal page', () => {
    const ids = new Set(ALL_LESSONS.map((l) => l.id));
    for (const { href } of [...MAIN_LINKS, ...ADMIN_LINKS, ...MORE_LINKS]) {
      // A new page: add it to PAGE_HELP in content.ts with the lesson its ? opens.
      expect(PAGE_HELP, href).toHaveProperty([href]);
      const lesson = PAGE_HELP[href];
      if (lesson) expect(ids.has(lesson), `${href} opens ${lesson}`).toBe(true);
    }
  });

  it('gives every lesson its own address', () => {
    const ids = ALL_LESSONS.map((l) => l.id);
    expect(ids.filter((id, i) => ids.indexOf(id) !== i)).toEqual([]);
    for (const id of ids) expect(id).toMatch(/^[a-z][a-z0-9-]*$/);
  });
});
