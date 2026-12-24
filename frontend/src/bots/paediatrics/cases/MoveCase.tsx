import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import type { CaseExtraProps } from '@/features/cases/pages';

import { useMoveCase, useMoves } from './api';

/**
 * Moving a check to the right child, and the line that says it happened.
 *
 * A family with more than one child picks which child the check is about at the start, and
 * picking the wrong one is easy. The move is shown on the case for good, naming where it came
 * from and who moved it: a clinical record is corrected in the open, not quietly rewritten.
 */
export function MoveCase({ c, detail }: CaseExtraProps) {
  const me = useCurrentUser();
  const move = useMoveCase(c.id);
  const { data } = useMoves(c.id);
  const [open, setOpen] = useState(false);
  if (!data) return null;
  const canMove = me.capabilities.move_case && data.siblings.length > 0;
  if (!canMove && data.moves.length === 0) return null;

  return (
    <div className="grid gap-1.5">
      {data.moves.map((m, i) => (
        <p key={i} className="text-muted-foreground text-[13px]">
          Moved from <b className="text-foreground">{m.was}</b> to <b className="text-foreground">{m.now}</b>{' '}
          by {m.by}, {when(m.at, '')}.
        </p>
      ))}
      {canMove &&
        (open ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px]">Move this check to:</span>
            <Select
              value=""
              onValueChange={(id) =>
                move.mutate(id, {
                  onSuccess: () => {
                    setOpen(false);
                    toast.success('Moved. The case now belongs to the other child.');
                  },
                  onError: (e) => toast.error(e.message),
                })
              }
            >
              <SelectTrigger size="sm" className="w-auto" aria-label="Which child this check belongs to">
                <SelectValue placeholder="Choose the child" />
              </SelectTrigger>
              <SelectContent>
                {data.siblings.map((s) => (
                  <SelectItem key={s.id} value={s.id}>
                    {s.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        ) : (
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground w-fit text-[13px] underline underline-offset-2"
            onClick={() => setOpen(true)}
          >
            This check is not about {detail.patient.name}?
          </button>
        ))}
    </div>
  );
}
