import type { Capability } from '@/features/auth/api';

export type NavLink = { href: string; label: string };

/** The main bar, each for the accounts that may open it. */
export const MAIN_LINKS: (NavLink & { needs: Capability })[] = [
  { href: '/admin', label: 'Triage Cases', needs: 'view_cases' },
  { href: '/assess', label: 'Clinician Assessment', needs: 'record_findings' },
  { href: '/families', label: 'Patient Registry', needs: 'use_registry' },
];

/** In the account menu, each for the accounts that may open it. */
export const ADMIN_LINKS: (NavLink & { needs: Capability })[] = [
  { href: '/staff', label: 'Staff Accounts', needs: 'manage_staff' },
  { href: '/access', label: 'Roles and permissions', needs: 'manage_access' },
  { href: '/availability', label: 'Chatbot availability', needs: 'pause_chatbot' },
  { href: '/audit', label: 'Audit Log', needs: 'read_audit' },
];

/** Also in the account menu, each for the accounts that may open it. */
export const MORE_LINKS: (NavLink & { needs: Capability })[] = [
  { href: '/announcements', label: 'Hospital announcements', needs: 'send_announcements' },
  { href: '/help', label: 'Help', needs: 'view_training' },
];
