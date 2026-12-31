import { Navigate, type RouteObject } from 'react-router';

import { FullPageMessage } from '@/components/FullPageMessage';
import { AppShell } from '@/components/layout/AppShell';
import { LoginPage } from '@/features/auth/LoginPage';
import { RequireAuth } from '@/features/auth/RequireAuth';

import { RouteError } from './RouteError';

/**
 * Each path here is also in SPA_PATHS (paths.ts) and SPA_PAGES (src/shalamar/web.py), where the
 * server checks the same level before sending the app. Pages load when first opened.
 */
export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage />, errorElement: <RouteError /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    hydrateFallbackElement: <FullPageMessage title="Loading…" />,
    errorElement: <RouteError />,
    children: [
      { path: '/', element: <Navigate to="/admin" replace /> },
      { path: '/admin', lazy: () => import('@/features/cases/route') },
      { path: '/assess', lazy: () => import('@/features/assess/route') },
      { path: '/audit', lazy: () => import('@/features/audit/route') },
      { path: '/availability', lazy: () => import('@/features/availability/route') },
      { path: '/staff', lazy: () => import('@/features/staff/route') },
      { path: '/access', lazy: () => import('@/features/access/route') },
      { path: '/families', lazy: () => import('@/features/registry/route') },
      { path: '/announcements', lazy: () => import('@/features/announcements/route') },
      { path: '/help', lazy: () => import('@/features/help/route') },
      { path: '/pages/:programme/:part', lazy: () => import('@/features/parts/route') },
      { path: '/training', element: <Navigate to="/help" replace /> },
    ],
  },
  {
    path: '*',
    element: (
      <FullPageMessage title="Page not found" link={{ label: 'Go to Triage Cases', href: '/admin' }} />
    ),
  },
];
