import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router';

import { reloadForUpdate } from '@/app/after-update';
import { Providers } from '@/app/Providers';
import { makeQueryClient } from '@/app/query-client';
import { routes } from '@/app/routes';

import './index.css';

// A page file of an earlier build, after an update: load the page again for the new build.
window.addEventListener('vite:preloadError', (event) => {
  if (reloadForUpdate()) event.preventDefault();
});

const router = createBrowserRouter(routes);

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root element');

createRoot(root).render(
  <StrictMode>
    <Providers client={makeQueryClient()}>
      <RouterProvider router={router} />
    </Providers>
  </StrictMode>,
);
