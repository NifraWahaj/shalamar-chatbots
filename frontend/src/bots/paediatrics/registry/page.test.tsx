import { screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { frontDeskMe, onNumber, opened } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

import { families, issued, paediatricForm } from '../test/fixtures';

beforeEach(() =>
  server.use(
    http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe)),
    http.get('/api/v2/registry/programmes', () => HttpResponse.json([paediatricForm])),
    http.post('/api/v2/registry/numbers/open', () =>
      HttpResponse.json(opened({ programmes: [onNumber(paediatricForm)] })),
    ),
    http.post('/api/v2/registry/children/family', async ({ request }) => {
      const { phone } = (await request.json()) as Schemas['PhoneIn'];
      return HttpResponse.json(families.find((f) => f.phone === phone));
    }),
  ),
);

/** The list has arrived (the card's heading shows while it loads). */
const loaded = () => screen.findByText('0300 0000101');

/** Opens the Khan family in the panel beside the list. */
async function openFamily(user: ReturnType<typeof renderApp>['user']) {
  const list = screen.getByRole('list', { name: 'Registered families' });
  await user.click(within(list).getByRole('button', { name: /0300 1112223/ }));
  return screen.findByRole('region', { name: 'Family of 0300 1112223' });
}

describe('The children on a number', () => {
  /** A child's New code, from the child's menu, confirmed: the dialog with the new code. */
  async function newChildCode(user: ReturnType<typeof renderApp>['user']) {
    const panel = await openFamily(user);
    await user.click(await within(panel).findByRole('button', { name: 'Actions for Hina Khan' }));
    await user.click(await screen.findByRole('menuitem', { name: 'New code' }));
    const confirm = await screen.findByRole('alertdialog', { name: 'Issue a new code for Hina Khan?' });
    await user.click(within(confirm).getByRole('button', { name: 'Issue new code' }));
    return screen.findByRole('dialog', { name: 'New code for Hina Khan' });
  }

  const childCode = () =>
    http.post('/api/v2/registry/children/:id/code', () =>
      HttpResponse.json({
        ...issued,
        codes: [
          { phone: '923014445556', relation: 'Mother', code: '777777', child: 'Hina Khan', child_id: 'c1' },
        ],
      }),
    );

  it('confirms before issuing a child a new code, then shows it', async () => {
    server.use(childCode());
    const { user } = renderApp('/families');
    await loaded();
    const dialog = await newChildCode(user);
    expect(within(dialog).getByText('777777')).toBeInTheDocument();
  });

  it("shows a QR code for the child's code when the chatbot has a WhatsApp number", async () => {
    server.use(
      http.post('/api/v2/registry/children/:id/code', () =>
        HttpResponse.json({
          ...issued,
          codes: [
            {
              phone: '923014445556',
              relation: 'Mother',
              code: '777777',
              child: 'Hina Khan',
              child_id: 'c1',
              qr_url: 'https://wa.me/15556644543?text=777777',
            },
          ],
        }),
      ),
    );
    const { user } = renderApp('/families');
    await loaded();
    const dialog = await newChildCode(user);
    expect(
      await within(dialog).findByRole('img', { name: 'QR code for Hina Khan code' }),
    ).toBeInTheDocument();
  });

  it('prints a slip with the child, the code and how to use it', async () => {
    server.use(childCode());
    const { user } = renderApp('/families');
    await loaded();
    const dialog = await newChildCode(user);
    await user.click(within(dialog).getByRole('button', { name: 'Print slip' }));
    const frame = await waitFor(() => {
      const f = document.querySelector<HTMLIFrameElement>('iframe[title="Code slip"]');
      if (!f) throw new Error('no slip yet');
      return f;
    });
    expect(frame.srcdoc).toContain('777777');
    expect(frame.srcdoc).not.toContain('1122');
    expect(frame.srcdoc).toContain('پیڈیاٹرکس واٹس ایپ چیٹ بوٹ');
  });

  it('opens a family in the panel, and corrects a child', async () => {
    let edit: unknown;
    server.use(
      http.patch('/api/v2/registry/children/:id', async ({ request, params }) => {
        edit = { id: params.id, ...((await request.json()) as object) };
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = renderApp('/families');
    await loaded();
    const panel = await openFamily(user);
    expect(await within(panel).findByText('Consent given')).toBeInTheDocument();
    // A family of children youngest first, each with their own code.
    expect(
      within(await within(panel).findByRole('list', { name: 'Children' })).getByText('Waiting for code'),
    ).toBeInTheDocument();
    await user.click(await within(panel).findByRole('button', { name: 'Actions for Hina Khan' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Correct name or date of birth' }));
    expect(await screen.findByText('Correct Hina Khan')).toBeInTheDocument();
    const name = screen.getByLabelText("Child's name");
    await user.clear(name);
    await user.type(name, 'Hina K. Khan');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() =>
      expect(edit).toEqual({
        id: 'c1',
        family: '923001112223',
        child: { name: 'Hina K. Khan', dob: '2024-02-01', mr: 'MR-901' },
        confirm_duplicate: false,
      }),
    );
  });
});
