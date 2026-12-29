import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import * as pages from '@/features/parts/own';
import { adminMe, frontDeskMe } from '@/test/fixtures';
import { ADMIN_LINKS, MAIN_LINKS, MORE_LINKS } from '@/components/layout/links';
import type { Lesson } from '@/features/help/content';
import { NO_LESSON, PAGE_HELP, STAGES } from '@/features/help/content';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

const signedIn = (me: object) => server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(me)));
const lessonCalled = (title: string) => screen.queryByText(title, { selector: 'summary' });

describe('Help', () => {
  it('shows each account only the tasks it can do', async () => {
    signedIn(frontDeskMe);
    renderApp('/help');
    expect(await screen.findByText('Register a family', { selector: 'summary' })).toBeInTheDocument();
    expect(lessonCalled('Act on a case')).toBeNull();
  });

  it('the ? in the bar opens the help for the page you are on', async () => {
    signedIn(frontDeskMe);
    renderApp('/families');
    expect(await screen.findByRole('link', { name: 'Help for this page' })).toHaveAttribute(
      'href',
      '/help#register-family',
    );
  });

  it('opens the task named in the address', async () => {
    signedIn(frontDeskMe);
    renderApp('/help#codes');
    const summary = await screen.findByText('Give each person their code', { selector: 'summary' });
    expect(summary.closest('details')).toHaveAttribute('open');
  });

  it('the old address still opens Help', async () => {
    signedIn(adminMe);
    renderApp('/training');
    expect(await screen.findByText('Register a family', { selector: 'summary' })).toBeInTheDocument();
  });

  it('keeps the shared tasks when a chatbot’s lessons fail to load', async () => {
    const load = vi.spyOn(pages, 'ownPages').mockRejectedValue(new Error('Unable to load lessons'));
    try {
      renderApp('/help');
      expect(await screen.findByText('Register a family', { selector: 'summary' })).toBeInTheDocument();
    } finally {
      load.mockRestore();
    }
  });

  it('shows Watch only for a task whose video has been added', async () => {
    signedIn(frontDeskMe);
    server.use(http.head('/help-videos/register-family.mp4', () => new HttpResponse(null, { status: 200 })));
    renderApp('/help#register-family');
    const summary = await screen.findByText('Register a family', { selector: 'summary' });
    const lesson = summary.closest('details')!;
    expect(await within(lesson).findByRole('button', { name: 'Watch' })).toBeInTheDocument();
    const codes = lessonCalled('Give each person their code')!.closest('details')!;
    expect(within(codes).queryByRole('button', { name: 'Watch' })).toBeNull();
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
