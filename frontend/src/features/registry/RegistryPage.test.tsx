import { screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import {
  childForm,
  clinicForm,
  found,
  frontDeskMe,
  issued,
  onNumber,
  opened,
  personCode,
} from '@/test/fixtures';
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

type User = ReturnType<typeof renderApp>['user'];

/** Registering is a popup, and the family's agreement is ticked first. */
async function openForm(user: User) {
  await waitFor(() => expect(screen.getByRole('button', { name: 'Register a family' })).toBeEnabled());
  await user.click(screen.getByRole('button', { name: 'Register a family' }));
  const form = await screen.findByRole('dialog', { name: 'Register a family' });
  expect(within(form).getByRole('button', { name: 'Register and issue code' })).toBeDisabled();
  await user.click(within(form).getByRole('checkbox', { name: "The family agreed: Child's illness" }));
}

async function fill(user: User, child: string) {
  await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
  await user.type(screen.getByLabelText('Child 1: name'), child);
  await user.type(screen.getByLabelText('Child 1: date of birth'), '2025-01-10');
}

/** Every person saved, as sent. */
function saves(): Schemas['RegisterPersonIn'][] {
  const sent: Schemas['RegisterPersonIn'][] = [];
  server.use(
    http.post('/api/v2/registry/people', async ({ request }) => {
      sent.push((await request.json()) as Schemas['RegisterPersonIn']);
      return HttpResponse.json(personCode, { status: 201 });
    }),
  );
  return sent;
}

describe('Patient Registry', () => {
  it('opens on what needs doing, and searches on the server', async () => {
    const asked: string[] = [];
    server.use(
      http.post('/api/v2/registry/find', async ({ request }) => {
        const { words } = (await request.json()) as { words: string };
        asked.push(words);
        return HttpResponse.json(
          words ? { numbers: words === 'sara' ? [found.numbers[1]] : [], more: false } : found,
        );
      }),
    );
    const { user } = renderApp('/families');
    await loaded();
    expect(screen.getByText(/Code waiting or expired, or registered today/)).toBeInTheDocument();
    expect(within(familyRows()[0]!).getByText('Waiting for code')).toBeInTheDocument();
    await user.type(screen.getByRole('searchbox', { name: 'Search families' }), 'sara');
    await waitFor(() => expect(familyRows()).toHaveLength(1));
    // One or two letters would be everyone: never asked for.
    expect(asked.filter((w) => w.length === 1 || w.length === 2)).toEqual([]);
    await user.type(screen.getByRole('searchbox', { name: 'Search families' }), 'xx');
    expect(await screen.findByText('No families match.')).toBeInTheDocument();
  });

  it('registers a family with one number and shows its code once', async () => {
    const sent = saves();
    const { user } = renderApp('/families');
    await openForm(user);
    await fill(user, 'Ali');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const dialog = await screen.findByRole('dialog', { name: 'Family registered' });
    expect(within(dialog).getByText('123456')).toBeInTheDocument();
    expect(within(dialog).getByText(/Valid once, for 24 hours/)).toBeInTheDocument();
    expect(sent).toEqual([
      {
        phone: '0300 7778889',
        relation: 'Mother',
        programme: 'paediatrics',
        values: { name: 'Ali', dob: '2025-01-10', mr: '' },
        agreed: true,
        to_existing: false,
        confirm_duplicate: false,
      },
    ]);
    await user.click(within(dialog).getByRole('button', { name: 'Register another family' }));
    await waitFor(() => expect(screen.queryByText('123456')).not.toBeInTheDocument());
    // Opened again: empty, and the agreement must be ticked again for the next family.
    expect(await screen.findByLabelText('Mobile number')).toHaveValue('');
    expect(screen.getByRole('checkbox', { name: /The family agreed/ })).not.toBeChecked();
  });

  it('asks before discarding a half-filled form', async () => {
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 7778889');
    await user.keyboard('{Escape}');
    const ask = await screen.findByRole('alertdialog', { name: 'Discard this family?' });
    await user.click(within(ask).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByLabelText('Mobile number')).toHaveValue('0300 7778889');
  });

  it('registers for two chatbots, each with its own tick; one that fails keeps what the other saved', async () => {
    let broken = true;
    const sent: Schemas['RegisterPersonIn'][] = [];
    server.use(
      http.get('/api/v2/registry/programmes', () => HttpResponse.json([childForm, clinicForm])),
      http.post('/api/v2/registry/people', async ({ request }) => {
        const body = (await request.json()) as Schemas['RegisterPersonIn'];
        sent.push(body);
        if (body.programme === 'clinic' && broken) return refuse(400, 'Cannot be reached just now.');
        return HttpResponse.json(
          { ...personCode, code: body.programme === 'clinic' ? '222222' : '111111' },
          { status: 201 },
        );
      }),
    );
    const { user } = renderApp('/families');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Register a family' })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: 'Register a family' }));
    await user.click(await screen.findByRole('checkbox', { name: "Child's illness" }));
    await user.click(screen.getByRole('checkbox', { name: 'Clinic visits' }));
    await fill(user, 'Ali');
    await user.type(screen.getByLabelText('Patient 1: name'), 'Sana');
    await user.click(screen.getByRole('checkbox', { name: "The family agreed: Child's illness" }));
    const save = screen.getByRole('button', { name: 'Register and issue code' });
    expect(save).toBeDisabled(); // the other chatbot's own tick is still off
    await user.click(screen.getByRole('checkbox', { name: 'The family agreed: Clinic visits' }));
    await user.click(save);

    const first = await screen.findByRole('dialog', { name: 'Codes so far' });
    expect(within(first).getByText('111111')).toBeInTheDocument();
    await user.click(within(first).getByRole('button', { name: 'Done' }));
    expect(await screen.findByText('Cannot be reached just now.')).toBeInTheDocument();
    broken = false;
    await user.click(screen.getByRole('button', { name: 'Try the rest again' }));
    const rest = await screen.findByRole('dialog', { name: 'Family registered' });
    expect(within(rest).getByText('222222')).toBeInTheDocument();
    // The child was saved once; the second chatbot joined the same number.
    expect(sent.map((b) => [b.programme, b.to_existing])).toEqual([
      ['paediatrics', false],
      ['clinic', true],
      ['clinic', true],
    ]);
  });

  it('sends staff to a number already registered instead of registering it again', async () => {
    server.use(http.post('/api/v2/registry/numbers/open', () => HttpResponse.json(opened())));
    const { user } = renderApp('/families');
    await openForm(user);
    await user.type(screen.getByLabelText('Mobile number'), '0300 1112223');
    await user.tab();
    expect(await screen.findByText('This number is already registered.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Register and issue code' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Open it' }));
    expect(await screen.findByRole('region', { name: /^Family of/ })).toBeInTheDocument();
  });

  it('says only that a number uses another chatbot, and lets staff go on', async () => {
    const elsewhere = opened({ elsewhere: true, programmes: [onNumber(childForm, { on: false })] });
    server.use(http.post('/api/v2/registry/numbers/open', () => HttpResponse.json(elsewhere)));
    const sent = saves();
    const { user } = renderApp('/families');
    await openForm(user);
    await fill(user, 'Ali');
    expect(await screen.findByText(/already uses another Shalamar chatbot/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    await screen.findByRole('dialog', { name: 'Family registered' });
    expect(sent[0]?.to_existing).toBe(true);
  });

  const possibly = () =>
    refuse(409, 'Possibly already registered: Hina Khan, born 1 Feb 2024.', {
      needs_confirm: true,
      duplicate: [
        { name: 'Hina Khan', dob: '2024-02-01', entered: 'Heena', family: '923001112223', numbers: [] },
      ],
    });

  it('asks about a possible duplicate, and registers anyway when told it is someone else', async () => {
    const confirmed: boolean[] = [];
    server.use(
      http.post('/api/v2/registry/people', async ({ request }) => {
        const body = (await request.json()) as Schemas['RegisterPersonIn'];
        confirmed.push(Boolean(body.confirm_duplicate));
        return body.confirm_duplicate ? HttpResponse.json(personCode, { status: 201 }) : possibly();
      }),
    );
    const { user } = renderApp('/families');
    await openForm(user);
    await fill(user, 'Heena');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const ask = await screen.findByRole('alertdialog', { name: 'Possibly already registered' });
    await user.click(within(ask).getByRole('button', { name: 'Someone else: register anyway' }));
    expect(await screen.findByRole('dialog', { name: 'Family registered' })).toBeInTheDocument();
    expect(confirmed).toEqual([false, true]);
  });

  it('shows the family the child may already be in, instead of registering', async () => {
    server.use(http.post('/api/v2/registry/people', possibly));
    const { user } = renderApp('/families');
    await openForm(user);
    await fill(user, 'Heena');
    await user.click(screen.getByRole('button', { name: 'Register and issue code' }));
    const ask = await screen.findByRole('alertdialog', { name: 'Possibly already registered' });
    await user.click(within(ask).getByRole('button', { name: 'Show me that family' }));
    expect(
      await screen.findByText('Not registered: showing the family that may already have Hina Khan.'),
    ).toBeInTheDocument();
    expect(await screen.findByRole('region', { name: 'Family of 0300 1112223' })).toBeInTheDocument();
  });

  describe('a number with another chatbot', () => {
    const sana = {
      id: 'p1',
      values: { name: 'Sana', hospital_no: 'MR-5' },
      code_state: 'expired',
      code_state_text: 'Code expired',
    } as const;
    const shown = (clinic: Partial<Schemas['NumberProgramme']>) =>
      server.use(
        http.post('/api/v2/registry/numbers/open', () =>
          HttpResponse.json(opened({ programmes: [onNumber(childForm), onNumber(clinicForm, clinic)] })),
        ),
      );

    it('adds it, copying the same person, once the family has agreed to it', async () => {
      shown({
        on: false,
        same_person: [{ from: "Child's illness", values: { name: 'Hina Khan', hospital_no: 'MR-901' } }],
      });
      const sent = saves();
      const { user } = renderApp('/families');
      await loaded();
      const panel = await openFamily(user);
      await user.click(await within(panel).findByRole('button', { name: 'Add Clinic visits' }));
      await user.click(within(panel).getByRole('button', { name: "Copy Hina Khan's details" }));
      const save = within(panel).getByRole('button', { name: 'Register and issue code' });
      expect(save).toBeDisabled();
      await user.click(within(panel).getByRole('checkbox', { name: 'The family agreed: Clinic visits' }));
      await user.click(save);
      await screen.findByRole('dialog', { name: 'Code for Hina Khan' });
      expect(sent[0]).toMatchObject({
        programme: 'clinic',
        values: { name: 'Hina Khan', hospital_no: 'MR-901' },
        to_existing: true,
      });
    });

    it('shows its people with their codes, and stops it for the number', async () => {
      shown({ people: [sana] });
      let stopped: unknown;
      server.use(
        http.post('/api/v2/registry/numbers/stop', async ({ request }) => {
          stopped = await request.json();
          return HttpResponse.json({ ok: true });
        }),
      );
      const { user } = renderApp('/families');
      await loaded();
      const panel = await openFamily(user);
      const list = await within(panel).findByRole('list', { name: 'Clinic visits: patients' });
      expect(within(list).getByText('Sana')).toBeInTheDocument();
      expect(within(list).getByText('Code expired')).toBeInTheDocument();
      expect(within(panel).queryByRole('button', { name: 'Add patient' })).toBeNull(); // one on a number
      await user.click(within(panel).getByRole('button', { name: 'Stop Clinic visits' }));
      await user.click(await screen.findByRole('button', { name: 'Stop it' }));
      await waitFor(() => expect(stopped).toEqual({ phone: '923001112223', programme: 'clinic' }));
    });

    it('says so when it cannot be reached, with the others still shown', async () => {
      shown({ failed: true });
      const { user } = renderApp('/families');
      await loaded();
      const panel = await openFamily(user);
      expect(await within(panel).findByText(/records cannot be reached/)).toBeInTheDocument();
      expect(await within(panel).findByRole('list', { name: 'Children' })).toBeInTheDocument();
    });
  });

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
    expect(await within(panel).findByText(/Chatbot language:/)).toHaveTextContent('Chatbot language: Urdu');
    await user.click(await within(panel).findByRole('button', { name: 'Actions for 0300 1112223' }));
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
    await user.click(await within(panel).findByRole('button', { name: 'Actions for 0300 1112223' }));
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
    await user.click(await within(panel).findByRole('button', { name: 'Actions for 0300 1112223' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).queryByRole('menuitem', { name: 'Correct this number' })).not.toBeInTheDocument();
  });

  it('does not offer staff the removal of a family', async () => {
    const { user } = renderApp('/families');
    await loaded();
    const panel = await openFamily(user);
    expect(await within(panel).findByRole('button', { name: 'Add child' })).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Add number' })).not.toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Remove family' })).not.toBeInTheDocument();
    // Closing the panel goes back to registering a family.
    await user.click(within(panel).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('button', { name: 'Register a family' })).toBeInTheDocument();
  });
});
