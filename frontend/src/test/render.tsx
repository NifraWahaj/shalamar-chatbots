import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router';

import { Providers } from '@/app/Providers';
import { makeQueryClient } from '@/app/query-client';
import { routes } from '@/app/routes';

/** The whole app at one address, as a browser would open it. */
export function renderApp(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const client = makeQueryClient();
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } });
  // No pause between keystrokes: every key event still fires, without waiting a timer tick
  // for each one, which on a busy machine is what made typing tests slow and fragile.
  const user = userEvent.setup({ delay: null });
  const view = render(
    <Providers client={client}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { ...view, user, router, client };
}
