import type { ReactNode } from 'react';

import type { Schemas } from '@/api/client';
import { VisualAid } from '@/components/chat/VisualAid';
import { cn } from '@/lib/utils';

import { LOOK } from './colours';

type ChatMessage = Schemas['ChatMessage'];

const NOTE_WHO: Record<string, string> = { doctor: 'To the doctor' };

/**
 * One message as the family sent or saw it, with its picture and buttons. `help`: what goes beside a
 * question ("Where this question comes from").
 */
export function Message({ m, help }: { m: ChatMessage; help?: ReactNode }) {
  if (m.direction === 'in') {
    return (
      <div className="flex flex-col items-start gap-1">
        <div className="max-w-[78%] rounded-lg bg-white px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm">
          {m.text}
        </div>
        {m.notes.map((n, i) => (
          <div
            key={i}
            className={cn(
              'max-w-[78%] rounded-md px-2 py-0.5 text-[12px]',
              n.kind === 'model' ? 'bg-[#eef4ff] text-[#1d4ed8]' : 'bg-secondary text-secondary-foreground',
            )}
          >
            <span className="font-semibold">{NOTE_WHO[n.kind] ?? 'Answer'}</span> {n.label}: <b>{n.value}</b>
            {n.quote && <span className="text-muted-foreground"> from “{n.quote}”</span>}
          </div>
        ))}
      </div>
    );
  }
  if (m.kind === 'section') {
    return (
      <div className="my-2 text-center">
        <span className="text-muted-foreground rounded-md bg-white/80 px-2.5 py-0.5 text-xs">{m.text}</span>
      </div>
    );
  }
  const d = m.data;
  if (m.kind === 'not_sent') {
    return (
      <div className="flex justify-end">
        <div
          role="note"
          className="border-destructive text-destructive max-w-[78%] rounded-lg border border-dashed bg-white px-3 py-1.5 text-[12.5px]"
        >
          <b>Not delivered</b>
          {d?.why && `: ${d.why}`}
          <p className="text-foreground whitespace-pre-line">{m.text}</p>
        </div>
      </div>
    );
  }
  if (m.kind === 'result') {
    const header = d?.header ?? '';
    const action = d?.action ?? '';
    return (
      <div className="flex justify-end">
        <div
          className={cn(
            'max-w-[78%] rounded-lg border-l-4 px-3 py-2 text-[13.5px] shadow-sm',
            d?.colour ? LOOK[d.colour].card : 'bg-white',
          )}
        >
          <b>{header}</b>
          {action && !action.toLowerCase().startsWith(header.toLowerCase()) && (
            <div className="whitespace-pre-line">{action}</div>
          )}
        </div>
      </div>
    );
  }
  const staff = m.kind === 'staff' || m.kind === 'doctor';
  return (
    <div className="flex items-start justify-end gap-1.5">
      <div
        className={cn(
          'max-w-[78%] rounded-lg px-3 py-1.5 text-[13.5px] whitespace-pre-line shadow-sm',
          staff ? 'border-l-4 border-l-[#7c3aed] bg-[#f5f3ff]' : 'bg-[#d9fdd3]',
          m.kind === 'note' && 'text-muted-foreground italic',
        )}
      >
        {staff && (
          <span className="block text-[11px] font-semibold text-[#6d28d9]">
            {m.kind === 'doctor' ? `${d?.by ?? 'Doctor'}, to the family` : 'Shalamar staff'}
          </span>
        )}
        {d?.image && <VisualAid src={`/media/${d.image}`} className="mb-1 max-w-[220px] rounded" />}
        {m.kind === 'doctor'
          ? m.text.replace(/^(.*?, Shalamar|Shalamar Hospital|شالامار ہسپتال): /, '')
          : m.text}
        {d?.options && (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {d.options.map((o, i) => (
              <span
                key={i}
                className="text-primary rounded-full border border-[#b7dccb] bg-white px-2 py-0.5 text-[12px]"
              >
                {o.label}
              </span>
            ))}
          </div>
        )}
      </div>
      {help}
    </div>
  );
}
