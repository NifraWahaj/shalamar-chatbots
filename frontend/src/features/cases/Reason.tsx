import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';

import { LOOK, type Colour } from './colours';

/** One reason for an outcome, in its colour; under it, where the rule is written. */
export function Reason({
  title,
  text,
  colour,
  children,
}: {
  title: string;
  text: string;
  colour: Colour | null;
  children?: ReactNode;
}) {
  return (
    <div className={cn('mb-2 rounded-md border-l-4 px-2.5 py-1.5', colour && LOOK[colour].card)}>
      <b>{title}</b>
      <p>{text}</p>
      <p className="text-muted-foreground text-xs">{children}</p>
    </div>
  );
}
