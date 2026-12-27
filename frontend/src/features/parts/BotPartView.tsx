import { useMemo, type ComponentType } from 'react';

import { type BotPart, usePartData } from './api';
import { ownOr } from './own';
import type { PartProps } from './pages';

function NotDrawn() {
  return (
    <p className="text-muted-foreground text-[13px]">This part is not in this version of the staff pages.</p>
  );
}

/** One of a chatbot's own parts: the platform fetches what it shows, the chatbot draws it. */
export function BotPartView({ part, caseId }: { part: BotPart; caseId?: string }) {
  const { data, act } = usePartData(part, caseId);
  const Own: ComponentType<PartProps & { programme: string }> = useMemo(
    () => ownOr<PartProps>((pages) => pages.parts?.[part.id], NotDrawn),
    [part.id],
  );
  if (data.isPending) return <p className="text-muted-foreground text-[13px]">Loading…</p>;
  if (!data.data) {
    return (
      <p role="alert" className="text-destructive text-[13px]">
        {data.error.message}
      </p>
    );
  }
  return (
    <Own
      programme={part.programme}
      data={data.data}
      act={part.can_act ? act.mutateAsync : undefined}
      busy={act.isPending}
    />
  );
}
