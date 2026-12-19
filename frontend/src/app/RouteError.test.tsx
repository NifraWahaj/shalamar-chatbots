import { render, screen } from '@testing-library/react';
import { createMemoryRouter, RouterProvider } from 'react-router';

import { isStaleBuild } from './after-update';
import { RouteError } from './RouteError';

function Broken(): never {
  throw new Error('Cannot read properties of undefined');
}

describe('a page that fails to show', () => {
  it('shows the portal’s own message, with a way to try again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const router = createMemoryRouter([{ path: '/', element: <Broken />, errorElement: <RouteError /> }]);
    render(<RouterProvider router={router} />);
    expect(await screen.findByRole('heading', { name: 'Something went wrong' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.queryByText(/Hey developer/)).not.toBeInTheDocument();
  });

  it('knows a page file from an earlier build', () => {
    expect(
      isStaleBuild(new TypeError('Failed to fetch dynamically imported module: /ui/assets/route-X.js')),
    ).toBe(true);
    expect(isStaleBuild(new Error('Cannot read properties of undefined'))).toBe(false);
  });
});
