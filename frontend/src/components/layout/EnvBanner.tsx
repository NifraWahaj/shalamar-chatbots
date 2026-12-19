import { envLabel } from '@/lib/env';

/** Outside production: a stripe on every page, so test data is never taken for real. */
export function EnvBanner() {
  if (!envLabel) return null;
  return (
    <div
      role="note"
      className="bg-warning-bg text-warning border-warning-line border-b px-5 py-1 text-center text-xs font-semibold"
    >
      {envLabel}
    </div>
  );
}
