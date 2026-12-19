import { useRouteError } from 'react-router';

import { FullPageMessage } from '@/components/FullPageMessage';

import { isStaleBuild, reloadForUpdate } from './after-update';

/** Any page that fails to show: the staff portal's own message, never the framework's. */
export function RouteError() {
  const error = useRouteError();
  if (isStaleBuild(error) && reloadForUpdate()) return <FullPageMessage title="Loading…" />;
  return (
    <FullPageMessage
      title="Something went wrong"
      detail="This page could not be shown. Please try again in a minute. If it keeps happening, tell the system administrator."
      action={{ label: 'Try again', onClick: () => window.location.reload() }}
      link={{ label: 'Go to Triage Cases', href: '/admin' }}
    />
  );
}
