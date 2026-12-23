import type { RouteObject } from 'react-router';

/**
 * Each chatbot's own pages in the staff portal, loaded when first opened. Each path is also in
 * src/shalamar/web.py (PAGES), where the server checks the permission before sending the app.
 */
export const chatbotRoutes: RouteObject[] = [
  // The paediatric chatbot's Patient Registry: its families and their children.
  { path: '/families', lazy: () => import('./paediatrics/registry/route') },
];
