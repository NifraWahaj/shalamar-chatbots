/**
 * The fixture accounts tools/e2e_server.py creates on its throwaway database. The password
 * is passed to that server (playwright.config.ts), so this is its only source.
 */
export const PASSWORD = 'e2e test password';

export const ACCOUNTS = {
  admin: { username: 'admin', name: 'Ayesha Admin' },
  lead: { username: 'lead', name: 'Lubna Lead' },
  doctor: { username: 'doctor', name: 'Dr Saad Consultant' },
  assessor: { username: 'assessor', name: 'Dr Amna Assessor' },
  viewer: { username: 'viewer', name: 'Vania Viewer' },
  frontdesk: { username: 'frontdesk', name: 'Fatima Front Desk' },
} as const;

export type Who = keyof typeof ACCOUNTS;
