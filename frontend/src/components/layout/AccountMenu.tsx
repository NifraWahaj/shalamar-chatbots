import {
  ChevronDownIcon,
  CircleHelpIcon,
  MegaphoneIcon,
  PowerIcon,
  ScrollTextIcon,
  ShieldCheckIcon,
  UsersIcon,
  type LucideIcon,
} from 'lucide-react';
import { useLocation } from 'react-router';

import { StatusDot } from '@/components/StatusDot';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useLogout } from '@/features/auth/api';
import { useCurrentUser } from '@/features/auth/current-user';
import { partHref, useBotParts } from '@/features/parts/api';
import type { Summary } from '@/features/system/summary';
import { initials } from '@/lib/format';
import { roleColour } from '@/lib/role-colours';
import { cn } from '@/lib/utils';

import { AppLink } from './AppLink';
import { ADMIN_LINKS, MORE_LINKS, type NavLink } from './links';

const ICON: Record<string, LucideIcon> = {
  '/staff': UsersIcon,
  '/access': ShieldCheckIcon,
  '/availability': PowerIcon,
  '/audit': ScrollTextIcon,
  '/announcements': MegaphoneIcon,
  '/help': CircleHelpIcon,
};
const sectionClass =
  'text-muted-foreground px-2.5 pt-2 pb-1 text-[10px] font-semibold tracking-[0.08em] uppercase';

/** Who is signed in, the pages kept out of the bar, system status, and Sign out. */
export function AccountMenu({
  status,
  onOpenStatus,
}: {
  status: Summary | undefined;
  onOpenStatus: () => void;
}) {
  const me = useCurrentUser();
  const logout = useLogout();
  const here = useLocation().pathname;
  const parts = useBotParts().data?.filter((p) => p.where === 'menu') ?? [];
  const chatbots = [...new Map(parts.map((p) => [p.programme, p.programme_name]))];

  const item = (l: NavLink) => {
    const Icon = ICON[l.href];
    return (
      <DropdownMenuItem key={l.href} asChild>
        <AppLink
          href={l.href}
          className={cn('text-[13.5px]', here === l.href && 'text-primary font-semibold')}
        >
          {Icon && <Icon className="text-muted-foreground size-4" />}
          {l.label}
        </AppLink>
      </DropdownMenuItem>
    );
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="flex shrink-0 items-center gap-2 rounded-full py-1 pr-1.5 pl-1 text-white hover:bg-white/12"
        title="Account"
      >
        {/* Named by the hidden word, not an aria-label: a label that differs from the visible
            initials is a mismatch for voice control users (WCAG 2.5.3). */}
        <span className="sr-only">Account</span>
        <span
          aria-hidden="true"
          className="text-primary grid size-8 place-items-center rounded-full bg-white text-[13px] font-bold"
        >
          {initials(me.name || me.username)}
        </span>
        <ChevronDownIcon className="size-3 opacity-80 max-[860px]:hidden" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[300px] p-1.5">
        <DropdownMenuLabel className="border-b px-2.5 pt-2.5 pb-3 font-normal">
          <b className="block text-sm">{me.name}</b>
          {me.job_title_name && (
            <span className="text-muted-foreground block text-[12px]">
              {me.job_title_name}
              {me.department && `, ${me.department}`}
            </span>
          )}
          <span className="mt-2 flex flex-wrap gap-1">
            {me.roles.map((r, i) => (
              <span
                key={r}
                className={cn('rounded px-1.5 py-0.5 text-[11px] font-medium', roleColour(r).chip)}
              >
                {me.role_titles[i]}
              </span>
            ))}
          </span>
        </DropdownMenuLabel>

        {me.capabilities.manage_staff ? (
          <DropdownMenuGroup>
            <div className={sectionClass}>Administration</div>
            {ADMIN_LINKS.map(item)}
          </DropdownMenuGroup>
        ) : me.capabilities.read_audit ? (
          // MS, Heads of Department and Director of Nursing: the Audit Log only, read-only.
          <DropdownMenuGroup>
            <div className={sectionClass}>Governance</div>
            {ADMIN_LINKS.filter((l) => l.href === '/audit').map(item)}
          </DropdownMenuGroup>
        ) : null}

        {MORE_LINKS.some((l) => me.capabilities[l.needs]) && (
          <DropdownMenuGroup>
            <div className={sectionClass}>Hospital</div>
            {MORE_LINKS.filter((l) => me.capabilities[l.needs]).map(item)}
          </DropdownMenuGroup>
        )}

        {/* Pages of a chatbot's own, under its name. */}
        {chatbots.map(([programme, name]) => (
          <DropdownMenuGroup key={programme}>
            <div className={sectionClass}>{name}</div>
            {parts
              .filter((p) => p.programme === programme)
              .map((p) => item({ href: partHref(p), label: p.title }))}
          </DropdownMenuGroup>
        ))}

        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem
            onSelect={onOpenStatus}
            className={cn(status?.state === 'fail' && 'text-destructive font-semibold')}
          >
            <StatusDot state={status?.state ?? 'ok'} className={cn(!status && 'bg-[#cfd8dc]')} />
            {status?.text ?? 'Checking…'}
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onSelect={() => logout.mutate()}>
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
