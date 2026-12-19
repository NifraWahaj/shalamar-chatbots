import { screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { frontDeskMe, issued } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { refuse, server } from '@/test/server';

beforeEach(() => server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(frontDeskMe))));

const familyRows = () =>
  within(screen.getByRole('list', { name: 'Registered families' })).getAllByRole('listitem');

/** Opens a family in the panel beside the list. */
async function openFamily(user: ReturnType<typeof renderApp>['user'], number = '0300 1112223') {
  await user.click(
    within(screen.getByRole('list', { name: 'Registered families' })).getByRole('button', {
      name: new RegExp(number),
    }),
  );
  return screen.findByRole('region', { name: `Family of ${number}` });
}

/** The list has arrived (the card's heading shows while it loads). */
const loaded = () => screen.findByText('0300 0000101');

/** Registering is a popup, and the parent's agreement is ticked first. */
async function openForm(user: { click: (el: Element) => Promise<void> }) {
  await user.click(await screen.findByRole('button', { name: 'Register a family' }));
  const form = await screen.findByRole('dialog', { name: 'Register a family' });
  expect(within(form).getByRole('button', { name: 'Register and issue code' })).toBeDisabled();
  await user.click(within(form).getByRole('checkbox', { name: 'The parent agreed' }));
}

describe('Patient Registry', () => {
  it('lists families', async () => {
    renderApp('/families');
    await loaded();
    const rows = familyRows();
    expect(rows).toHaveLength(2);
    // The list only flags what needs doing: here a child's code not yet used.
    expect(within(rows[0]!).getByText('Waiting for code')).toBeInTheDocument();
    expect(within(rows[1]!).queryByText('Active')).toBeNull();
    // Nothing open: the panel is the form to register a family.
    expect(screen.getByRole('button', { name: 'Register a family' })).toBeInTheDocument();
  });

  it('searches by a number written the local way', async () => {
    const { user } = renderApp('/families');
    await loaded();
    await user.type(screen.getByRole('searchbox', { name: 'Search families' }), '0300 0000');
    expect(familyRows()).toHaveLength(1);
    expect(within(familyRows()[0]!).getByText('0300 0000101')).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox', { name: 'Search families' }));
    await user.type(screen.getByRole('searchbox', { name: 'Search families' }), 'nobody');
    expect(screen.getByText('No families match.')).toBeInTheDocument();
  });

  it('registers a family with one number and shows its code once', async () => {
    let sent: Schemas['RegisterIn'] | undefined;
    server.use(
      http.post('/api/v2/registry/families', async ({ request }) => {
        sent = (await request.json()) as Schemas['RegisterIn'];
        return HttpResponse.json(issued, { status: 201 });
      }),
    );
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
    await user.type(screen.getByLabelText('Child 1: name'), 'Ali');
    await user.type(screen.getByLabelText('Child 1: date of birth'), '2025-01-10');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));

    const dialog = await screen.findByRole('dialog', { name: 'Family registered' });
    expect(within(dialog).getByText('123456')).toBeInTheDocument();
    expect(within(dialog).getByText(/Valid once, for 24 hours/)).toBeInTheDocument();
    expect(sent).toEqual({
      numbers: [{ phone: '0300 7778889', relation: 'Mother' }],
      children: [{ name: 'Ali', dob: '2025-01-10', mr: '' }],
      parent_agreed: true,
      confirm_duplicate: false,
    });
    await user.click(within(dialog).getByRole('button', { name: 'Done' }));
    await waitFor(() => expect(screen.queryByText('123456')).not.toBeInTheDocument());
    // Opened again: empty, and the agreement must be ticked again for the next family.
    await user.click(screen.getByRole('button', { name: 'Register a family' }));
    expect(await screen.findByLabelText('Mobile number')).toHaveValue('');
    expect(screen.getByRole('checkbox', { name: 'The parent agreed' })).not.toBeChecked();
  });

  it('asks before discarding a half-filled form, and offers the next family after registering', async () => {
    server.use(
      http.post('/api/v2/registry/families', () =>
        HttpResponse.json(
          {
            ok: true,
            phone: '923007778889',
            code: '123456',
            codes: [
              {
                phone: '923007778889',
                relation: 'Mother',
                code: '123456',
                child: 'Ali',
                child_id: 'k',
                qr_url: '',
              },
            ],
            code_hours: 24,
            warnings: [],
          },
          { status: 201 },
        ),
      ),
    );
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
    await user.keyboard('{Escape}');
    const ask = await screen.findByRole('alertdialog', { name: 'Discard this family?' });
    await user.click(within(ask).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByLabelText('Mobile number')).toHaveValue('0300 7778889');

    await user.type(screen.getByLabelText('Child 1: name'), 'Ali');
    await user.type(screen.getByLabelText('Child 1: date of birth'), '2025-01-10');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const done = await screen.findByRole('dialog', { name: 'Family registered' });
    await user.click(within(done).getByRole('button', { name: 'Register another family' }));
    const form = await screen.findByRole('dialog', { name: 'Register a family' });
    expect(within(form).getByLabelText('Mobile number')).toHaveValue('');
    expect(within(form).getByRole('checkbox', { name: 'The parent agreed' })).not.toBeChecked();
  });

  it('asks about a possible duplicate, and registers anyway when told it is a different child', async () => {
    const confirmed: boolean[] = [];
    server.use(
      http.post('/api/v2/registry/families', async ({ request }) => {
        const body = (await request.json()) as Schemas['RegisterIn'];
        confirmed.push(Boolean(body.confirm_duplicate));
        return body.confirm_duplicate
          ? HttpResponse.json(issued, { status: 201 })
          : refuse(409, 'Possibly already registered: Hina Khan, born 1 Feb 2024.', {
              needs_confirm: true,
              duplicate: [
                {
                  name: 'Hina Khan',
                  dob: '2024-02-01',
                  entered: 'Heena',
                  family: '923001112223',
                  numbers: [],
                },
              ],
            });
      }),
    );
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
    await user.type(screen.getByLabelText('Child 1: name'), 'Heena');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const ask = await screen.findByRole('alertdialog', { name: 'Possibly already registered' });
    await user.click(within(ask).getByRole('button', { name: 'Different child: register anyway' }));
    expect(await screen.findByRole('dialog', { name: 'Family registered' })).toBeInTheDocument();
    expect(confirmed).toEqual([false, true]);
  });

  it('shows the family the child may already be in, instead of registering', async () => {
    server.use(
      http.post('/api/v2/registry/families', () =>
        refuse(409, 'Possibly already registered: Hina Khan.', {
          needs_confirm: true,
          duplicate: [
            { name: 'Hina Khan', dob: '2024-02-01', entered: 'Heena', family: '923001112223', numbers: [] },
          ],
        }),
      ),
    );
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const ask = await screen.findByRole('alertdialog', { name: 'Possibly already registered' });
    await user.click(within(ask).getByRole('button', { name: 'Show me that family' }));
    expect(
      await screen.findByText('Not registered: showing the family that may already have Hina Khan.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'Search families' })).toHaveValue('2223');
    expect(familyRows()).toHaveLength(1);
  });

  /** A child's New code, from the child's menu, confirmed: the dialog with the new code. */
  async function newChildCode(user: ReturnType<typeof renderApp>['user']) {
    const panel = await openFamily(user);
    await user.click(within(panel).getByRole('button', { name: 'Actions for Hina Khan' }));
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
    expect(frame.srcdoc).toContain('بچوں کا واٹس ایپ چیٹ بوٹ');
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
    expect(within(panel).getAllByText(/Consent given/)).toHaveLength(2);
    // A family of children youngest first, each with their own code.
    expect(
      within(within(panel).getByRole('list', { name: 'Children' })).getByText('Waiting for code'),
    ).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Actions for Hina Khan' }));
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

  // Staff must be able to change a family's language: a family who cannot read the language
  // they are stuck in cannot be told the words that change it.
  it("changes a family's language", async () => {
    let sent: Schemas['LanguageIn'] | undefined;
    server.use(
      http.post('/api/v2/registry/numbers/language', async ({ request }) => {
        sent = (await request.json()) as Schemas['LanguageIn'];
        return HttpResponse.json({ ok: true });
      }),
    );
    const { user } = renderApp('/families');
    await loaded();
    // Shown as the family chose it; changing it is tucked in the number's menu, with a warning.
    const panel = await openFamily(user);
    expect(within(panel).getByText(/Chatbot language:/)).toHaveTextContent('Chatbot language: Urdu');
    await user.click(within(panel).getByRole('button', { name: 'Actions for 0300 1112223' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Change chatbot language to English' }));
    await user.click(await screen.findByRole('button', { name: 'Change to English' }));
    await vi.waitFor(() => expect(sent).toEqual({ phone: '923001112223', language: 'en' }));
  });

  // A family has one number, so a wrong digit sends every code to a stranger: staff must be
  // able to correct it without removing the family and registering them again.
  it('corrects a wrong digit in a number, for staff who may', async () => {
    // Front desk keeps the registry; correcting a number needs the permission that removes a
    // family, because it moves every record the number holds.
    const senior = {
      ...frontDeskMe,
      capabilities: { ...frontDeskMe.capabilities, remove_family: true },
    };
    server.use(http.get('/api/v2/auth/me', () => HttpResponse.json(senior)));
    let sent: Schemas['NewNumberIn'] | undefined;
    server.use(
      http.post('/api/v2/registry/numbers/change', async ({ request }) => {
        sent = (await request.json()) as Schemas['NewNumberIn'];
        return HttpResponse.json({
          ok: true,
          phone: '923001112224',
          was: '923001112223',
          reissue_codes: true,
        });
      }),
    );
    const { user } = renderApp('/families');
    await loaded();
    const panel = await openFamily(user);
    await user.click(within(panel).getByRole('button', { name: 'Actions for 0300 1112223' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Correct this number' }));

    await user.type(await screen.findByLabelText('The corrected mobile number'), '0300 1112224');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    // Confirmed first: it moves every record the number holds.
    await user.click(await screen.findByRole('button', { name: 'Change the number' }));
    await vi.waitFor(() => expect(sent).toEqual({ phone: '923001112223', new_phone: '0300 1112224' }));
  });

  it('does not offer the correction of a number to staff who may not remove a family', async () => {
    const { user } = renderApp('/families');
    await loaded();
    const panel = await openFamily(user);
    await user.click(within(panel).getByRole('button', { name: 'Actions for 0300 1112223' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).queryByRole('menuitem', { name: 'Correct this number' })).not.toBeInTheDocument();
  });

  it('does not offer staff the removal of a family', async () => {
    const { user } = renderApp('/families');
    await loaded();
    const panel = await openFamily(user);
    expect(within(panel).getByRole('button', { name: 'Add child' })).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Add number' })).not.toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Remove family' })).not.toBeInTheDocument();
    // Closing the panel goes back to registering a family.
    await user.click(within(panel).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('button', { name: 'Register a family' })).toBeInTheDocument();
  });
});
