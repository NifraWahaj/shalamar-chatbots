/**
 * The staff pages, all drawn by this app. Anything else on the server (a source's PDF,
 * media) is loaded, not routed to.
 */
export const SPA_PATHS = [
  '/',
  '/access',
  '/admin',
  '/assess',
  '/audit',
  '/availability',
  '/login',
  '/staff',
  '/families',
  '/announcements',
  '/help',
  '/training',
] as const;

/** A chatbot's own page (features/parts/BotPage.tsx). */
const BOT_PAGE = /^\/pages\/[a-z][a-z0-9_]*\/[a-z][a-z0-9_]*$/;

export function isSpaPath(href: string): boolean {
  const path = (href.split(/[?#]/)[0] ?? '').replace(/(.)\/$/, '$1') || '/';
  return (SPA_PATHS as readonly string[]).includes(path) || BOT_PAGE.test(path);
}

/** Where to go after signing in: a page on this site only, never another site. */
export function safeNext(next: string | null): string {
  // "//evil.example" and "/\\evil.example" are both read by browsers as another site.
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) return '/admin';
  return next;
}
