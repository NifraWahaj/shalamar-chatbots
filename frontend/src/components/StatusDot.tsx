import { cn } from '@/lib/utils';

const COLOUR = {
  ok: 'bg-success',
  warn: 'bg-[#E0A100]',
  fail: 'bg-destructive',
  info: 'bg-primary',
} as const;

/** A small coloured dot: ok / warn / fail (and info, for alerts). */
export function StatusDot({ state, className }: { state: keyof typeof COLOUR; className?: string }) {
  return (
    <i
      aria-hidden="true"
      className={cn('inline-block size-2 flex-none rounded-full', COLOUR[state], className)}
    />
  );
}
