import type { Capability } from '@/features/auth/api';

export type NavLink = { href: string; label: string };

/** The main bar, each for the accounts that may open it. */
export const MAIN_LINKS: (NavLink & { needs: Capability })[] = [
  { href: '/admin', label: 'Triage Cases', needs: 'view_cases' },
  { href: '/families', label: 'Patient Registry', needs: 'use_registry' },
];

/** In the account menu: administration, and a testing tool kept out of the main bar. */
export const ADMIN_LINKS: NavLink[] = [
  { href: '/staff', label: 'Staff Accounts' },
  { href: '/access', label: 'Roles and permissions' },
  { href: '/availability', label: 'Chatbot availability' },
  { href: '/audit', label: 'Audit Log' },
];

/** Also in the account menu, each for the accounts that may open it. */
export const MORE_LINKS: (NavLink & { needs: Capability })[] = [
  { href: '/announcements', label: 'Hospital announcements', needs: 'send_announcements' },
  { href: '/help', label: 'Help', needs: 'view_training' },
];
