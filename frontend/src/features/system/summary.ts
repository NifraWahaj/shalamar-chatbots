import { when } from '@/lib/format';

import type { Paused, SystemStatus } from './api';

export type State = 'ok' | 'warn' | 'fail';
export type Row = { name: string; state: State; detail: string };
export type Summary = { state: State; text: string; rows: Row[] };

export const CHATBOT_ROW = 'Chatbot for families';
export const DELIVERY_ROW = 'Message delivery';
export const OTHER_ROW = 'The rest of the system';

/** "Planned update or maintenance (new rules going in)". */
export function pauseReason(p: Paused): string {
  return p.note ? `${p.reason_label} (${p.note})` : p.reason_label;
}

/**
 * What the bar and the status panel say: the chatbot for families first (paused for
 * everyone is a failure), then each check. Administrators get every check; everyone else
 * only whether something is wrong, since there is nothing they could do about it. The
 * server decides the colour (status.state), so the two views never disagree.
 */
export function summarise(status: SystemStatus): Summary {
  const p = status.pause.paused;
  const chatbot: Row = p
    ? {
        name: CHATBOT_ROW,
        state: 'fail',
        detail:
          `Paused for everyone since ${when(p.at)} by ${p.by}: ${pauseReason(p)}. ` +
          `${p.wrote} ${p.wrote === 1 ? 'family has' : 'families have'} written since ` +
          '(told it is not available each time they write; emergencies still answered).',
      }
    : { name: CHATBOT_ROW, state: 'ok', detail: 'Running for all families.' };

  if (!status.health) {
    const broken = status.state === 'fail' && !p;
    const rows: Row[] = [
      chatbot,
      broken
        ? {
            name: OTHER_ROW,
            state: 'fail',
            detail: 'A system check has failed. Contact the system administrator.',
          }
        : { name: OTHER_ROW, state: 'ok', detail: 'Working.' },
    ];
    const text = p
      ? 'Chatbot paused for all families'
      : broken
        ? 'Something is not working'
        : 'All systems working';
    return { state: status.state, text, rows };
  }

  const rows: Row[] = [chatbot, ...status.health.items];
  const fails = rows.filter((r) => r.state === 'fail').length;
  const warns = rows.filter((r) => r.state === 'warn').length;
  const text = p
    ? 'Chatbot paused for all families'
    : fails
      ? `${fails} ${fails > 1 ? 'problems' : 'problem'}`
      : warns
        ? `Working, ${warns} to check`
        : 'All systems working';
  return { state: status.state, text, rows };
}
