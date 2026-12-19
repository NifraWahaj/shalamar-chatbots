import { Outlet } from 'react-router';

import { EnvBanner } from './EnvBanner';
import { PauseBanner } from './PauseBanner';
import { TopBar } from './TopBar';

/** Every signed-in page: a link past the bar for keyboard users, the environment stripe, the app
 * bar, a red strip while paused, then the page (its title and all its content) as the main area. */
export function AppShell() {
  return (
    <div className="min-h-screen">
      <a
        href="#main"
        className="bg-card text-primary sr-only z-50 rounded-md px-4 py-2 font-semibold shadow-lg focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to main content
      </a>
      <EnvBanner />
      <TopBar />
      <PauseBanner />
      <main id="main" tabIndex={-1} className="outline-none">
        <Outlet />
      </main>
    </div>
  );
}
