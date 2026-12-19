import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { whenFull } from '@/lib/format';

import { useAccessHistory } from './api';

/** Every saved version, newest first: who, when and why. The details are in the Audit Log. */
export function HistoryDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const history = useAccessHistory(open);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>History</DialogTitle>
          <DialogDescription>
            Every saved version. What each changed, role by role, is in the Audit Log.
          </DialogDescription>
        </DialogHeader>
        {history.isPending ? (
          <p className="text-muted-foreground text-xs">Loading…</p>
        ) : history.data?.length ? (
          <ol className="grid gap-2">
            {history.data.map((h) => (
              <li key={h.version} className="rounded-md border p-3 text-[13px]">
                <b>Version {h.version}</b>
                <span className="text-muted-foreground">
                  {' '}
                  · {h.changed_by}, {whenFull(h.changed_at)}
                </span>
                <p className="mt-1">{h.note}</p>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-muted-foreground text-sm">
            No changes saved. The default configuration is in use.
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
