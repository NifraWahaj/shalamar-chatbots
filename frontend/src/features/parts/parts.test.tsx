import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';

import type { Schemas } from '@/api/client';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';

import { ownOr } from './own';
import type { BotPages } from './pages';

const clinic: Schemas['BotPart'] = {
  programme: 'sample',
  programme_name: 'Sample',
  id: 'clinic',
  title: 'Clinic list',
  where: 'menu',
  can_act: false,
};

type Props = { word: string };
const Shared = ({ word }: Props) => <p>shared {word}</p>;
const pick = (view: (p: Props) => React.ReactNode) => () => view;
const folder = (load: () => Promise<{ default: BotPages }>) => new Map([['sample', load]]);
const none = () => Promise.resolve({ default: {} });

describe('a chatbot’s own component', () => {
  beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}));

  it('is shown for its programme, and the shared one for a chatbot with no folder', async () => {
    const View = ownOr<Props>(
      pick(({ word }) => <p>own {word}</p>),
      Shared,
      folder(none),
    );
    render(
      <>
        <View programme="sample" word="a" />
        <View programme="other" word="b" />
      </>,
    );
    expect(await screen.findByText('own a')).toBeInTheDocument();
    expect(screen.getByText('shared b')).toBeInTheDocument();
  });

  it('crashes in its own box, and can be tried again', async () => {
    let broken = true;
    const View = ownOr<Props>(
      pick(() => {
        if (broken) throw new Error('broken');
        return <p>mended</p>;
      }),
      Shared,
      folder(none),
    );
    render(
      <>
        <p>the rest of the page</p>
        <View programme="sample" word="a" />
      </>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('This part could not be shown');
    expect(screen.getByText('the rest of the page')).toBeInTheDocument();
    broken = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('mended')).toBeInTheDocument();
  });

  it('that cannot be loaded says so in its own box', async () => {
    const View = ownOr<Props>(
      () => undefined,
      Shared,
      folder(() => Promise.reject(new Error('no file'))),
    );
    render(<View programme="sample" word="a" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('This part could not be shown');
  });
});

describe('a chatbot’s own page', () => {
  it('is in the account menu under its name, and opens', async () => {
    server.use(
      http.get('/api/v2/parts', () => HttpResponse.json([clinic])),
      http.get('/api/v2/programmes/sample/parts/clinic', () => HttpResponse.json({})),
    );
    const { user, router } = renderApp('/families');
    await user.click(await screen.findByRole('button', { name: 'Account' }));
    expect(await screen.findByText('Sample')).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: 'Clinic list' }));
    // Sample has no folder in this build: said in its place, not a blank page.
    expect(await screen.findByText(/not in this version of the staff pages/)).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/pages/sample/clinic');
  });

  it('that this account may not open is not found', async () => {
    renderApp('/pages/sample/clinic');
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('shows why when its chatbot does not answer', async () => {
    server.use(
      http.get('/api/v2/parts', () => HttpResponse.json([clinic])),
      http.get('/api/v2/programmes/sample/parts/clinic', () =>
        HttpResponse.json(
          { error: 'This chatbot is temporarily unavailable. Please try again.' },
          { status: 503 },
        ),
      ),
    );
    renderApp('/pages/sample/clinic');
    expect(await screen.findByRole('alert')).toHaveTextContent('temporarily unavailable');
  });
});
