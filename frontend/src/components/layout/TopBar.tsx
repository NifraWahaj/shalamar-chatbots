import { CircleHelpIcon } from 'lucide-react';
import { useState } from 'react';
import { useLocation } from 'react-router';

import { Logo } from '@/components/Logo';
import { StatusDot } from '@/components/StatusDot';
import { useCurrentUser } from '@/features/auth/current-user';
import { partHref, useBotParts } from '@/features/parts/api';
import { useSystemStatus } from '@/features/system/api';
import { summarise } from '@/features/system/summary';
import { cn } from '@/lib/utils';

import { AccountMenu } from './AccountMenu';
import { AlertsBell } from './AlertsBell';
import { AppLink } from './AppLink';
import { ADMIN_LINKS, MAIN_LINKS } from './links';
import { SystemStatusDialog } from './SystemStatusDialog';

/** Which help lesson the "?" opens on each page (src/features/help/content.ts). */
const HELP_FOR: Record<string, string> = {
  '/admin': 'list',
  '/families': 'register-family',
  '/announcements': 'announce',
  '/availability': 'pause',
  '/audit': 'audit',
  '/staff': 'roles',
  '/access': 'roles',
};

const linkClass = 'rounded-lg px-3 py-[7px] font-medium whitespace-nowrap max-[860px]:px-2';
const linkOff = 'text-white/85 hover:bg-white/12 hover:text-white';
const linkOn = 'text-primary bg-white font-semibold';

/** The green bar on every staff page: the brand, where you can go, status, alerts, account. */
export function TopBar() {
  const me = useCurrentUser();
  const here = useLocation().pathname;
  const status = useSystemStatus();
  const [statusOpen, setStatusOpen] = useState(false);
  const summary = status.data && summarise(status.data);
  // On a page from the account menu, show where you are in the bar too.
  const parts = useBotParts().data ?? [];
  const own = parts.filter((p) => p.where === 'menu').map((p) => ({ href: partHref(p), label: p.title }));
  const menuPage = [...ADMIN_LINKS, ...own].find((l) => l.href === here);

  return (
    <header className="bg-primary relative z-40 flex h-14 items-center gap-4 px-5 text-white max-[400px]:gap-2 max-[400px]:px-2">
      <nav aria-label="Main" className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
        <AppLink
          href="/admin"
          className="mr-[18px] flex items-center gap-2.5 whitespace-nowrap max-[860px]:mr-1.5"
        >
          <Logo />
          {/* Below 400px only the logo shows, so the bar fits a 320px screen; the name stays for
              screen readers. */}
          <span className="max-[400px]:sr-only">
            <b className="block text-[15px] leading-tight font-bold">Shalamar Triage</b>
            <small className="block text-[11.5px] leading-tight opacity-80 max-[860px]:hidden">
              Shalamar Hospital
            </small>
          </span>
        </AppLink>
        {/* Scrolls rather than pushing the page wide: at 320px (WCAG 1.4.10) the links do not
            fit beside the brand and the account controls. Focusable so it scrolls by keyboard. */}
        <div
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="relative flex min-w-0 gap-0.5 overflow-x-auto focus-visible:ring-2 focus-visible:ring-white/70 focus-visible:outline-none"
        >
          {MAIN_LINKS.filter((l) => me.capabilities[l.needs]).map((l) => (
            <AppLink
              key={l.href}
              href={l.href}
              aria-current={here === l.href ? 'page' : undefined}
              className={cn(linkClass, here === l.href ? linkOn : linkOff)}
            >
              {l.label}
            </AppLink>
          ))}
          {menuPage && (
            <AppLink href={menuPage.href} aria-current="page" className={cn(linkClass, linkOn)}>
              {menuPage.label}
            </AppLink>
          )}
        </div>
        <span className="flex-1" />

        {/* In the bar only when something needs looking at. */}
        {summary && summary.state !== 'ok' && (
          <button
            type="button"
            title="System status"
            // On a phone the words are hidden: the name says what the button is either way.
            aria-label={`System status: ${summary.text}`}
            onClick={() => setStatusOpen(true)}
            className={cn(
              // shrink-0 and min-h-6: as a flex child it was squeezed to 30x18, under the 24px
              // minimum target (WCAG 2.5.8).
              'flex min-h-6 shrink-0 items-center gap-[7px] rounded-full px-[11px] py-[5px] text-[12.5px] whitespace-nowrap',
              summary.state === 'fail'
                ? 'text-destructive bg-white font-semibold'
                : 'bg-white/12 hover:bg-white/20',
            )}
          >
            <StatusDot
              state={summary.state}
              className={summary.state === 'warn' ? 'bg-[#FFD54F]' : undefined}
            />
            <span className="max-[860px]:hidden">{summary.text}</span>
          </button>
        )}
        {me.capabilities.view_training && here !== '/help' && (
          <AppLink
            href={`/help${HELP_FOR[here] ? `#${HELP_FOR[here]}` : ''}`}
            title="Help for this page"
            aria-label="Help for this page"
            className="grid size-9 shrink-0 place-items-center rounded-full text-white/85 hover:bg-white/12 hover:text-white"
          >
            <CircleHelpIcon className="size-5" />
          </AppLink>
        )}
        {(me.capabilities.see_alerts || me.capabilities.see_admin_alerts || me.capabilities.use_registry) && (
          <AlertsBell opensCases={me.capabilities.view_cases} />
        )}
        <AccountMenu status={summary} onOpenStatus={() => setStatusOpen(true)} />
      </nav>
      <SystemStatusDialog open={statusOpen} onOpenChange={setStatusOpen} />
    </header>
  );
}
