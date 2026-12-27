import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { when } from '@/lib/format';

import { useAssignment, useReview, useTake, type AssignmentView } from './api';
import { NoteDialog } from './NoteDialog';

function status(a: NonNullable<AssignmentView['assignment']>): string {
  if (a.status === 'reviewed') return `Reviewed by ${a.reviewed_by} · ${when(a.reviewed_at)}`;
  return `Since ${when(a.assigned_at)}`;
}

/** Who is looking after the case (src/shalamar/assign.py): take it, mark it reviewed. */
export function AssignmentBar({ caseId }: { caseId: string }) {
  const view = useAssignment(caseId);
  const take = useTake(caseId);
  const review = useReview(caseId);
  const [reviewing, setReviewing] = useState(false);
  const failed = (e: Error) => toast.error(e.message);

  const v = view.data;
  if (!v) return null;
  const a = v.assignment;
  return (
    <section aria-label="Case assignment" className="bg-card rounded-lg border px-3 py-2 text-[13px]">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-muted-foreground text-[11px] font-bold tracking-wider uppercase">
          Case assignment
        </span>
        <b>{a ? a.assignee_name : '—'}</b>
        <span className="text-muted-foreground text-xs">{a ? status(a) : 'Unassigned'}</span>
        {a?.note && <span className="text-xs italic">“{a.note}”</span>}
        <span className="ml-auto flex gap-2">
          {v.can.take && (
            <Button size="sm" variant="outline" onClick={() => take.mutate(undefined, { onError: failed })}>
              {a && a.status !== 'reviewed' ? 'Take over case' : 'Take case'}
            </Button>
          )}
          {v.can.review && (
            <Button size="sm" variant="outline" onClick={() => setReviewing(true)}>
              Mark case reviewed
            </Button>
          )}
        </span>
      </div>
      <NoteDialog
        open={reviewing}
        title="Mark case reviewed"
        description="Your name is recorded with the review."
        label="Note (optional)"
        confirmLabel="Mark case reviewed"
        onClose={() => setReviewing(false)}
        onConfirm={(note) => {
          setReviewing(false);
          review.mutate(note, { onError: failed });
        }}
      />
    </section>
  );
}
