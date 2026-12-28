import { when } from '@/lib/format';

import type { ChatbotState, Paused, SystemStatus } from './api';

export type State = 'ok' | 'warn' | 'fail';
export type Row = { name: string; state: State; detail: string };
export type Summary = { state: State; text: string; rows: Row[] };

export const CHATBOT_ROW = 'Chatbot for families';
export const CHATBOTS_ROW = 'Chatbots for families';
export const DELIVERY_ROW = 'Message delivery';
export const OTHER_ROW = 'Other system checks';

/** "Planned update or maintenance (new rules going in)". */
export function pauseReason(p: Paused): string {
  return p.note ? `${p.reason_label} (${p.note})` : p.reason_label;
}

export type OnePaused = { name: string; paused: Paused };

/** The chatbots paused on their own, whether or not every chatbot is paused. */
export const pausedAlone = (pause: SystemStatus['pause']): OnePaused[] =>
  pause.chatbots.flatMap(({ name, paused }) => (paused ? [{ name, paused }] : []));

const wrote = (p: Paused) =>
  `${p.wrote} ${p.wrote === 1 ? 'family has' : 'families have'} written since ` +
  '(told it is not available each time they write; emergencies are not detected).';

/** "One", "One and Two", "4 chatbots": short enough for the bar however many there are. */
const named = (names: string[]) => (names.length > 2 ? `${names.length} chatbots` : names.join(' and '));

/** The chatbots that are not working, those with the same problem on one row. */
function problemRows(broken: ChatbotState[]): Row[] {
  const together = new Map<string, ChatbotState[]>();
  for (const one of broken) together.set(one.detail, [...(together.get(one.detail) ?? []), one]);
  return [...together].map(([detail, those]) => {
    const since = those.length === 1 ? those[0]?.since : null;
    return {
      name: those.map((one) => one.name).join(', '),
      state: 'fail',
      detail: since ? `${detail} Since ${when(since)}.` : detail,
    };
  });
}

/** The chatbots: one line for all of them, then a row only for those paused or not working. */
function chatbotRows(status: SystemStatus): Row[] {
  const p = status.pause.paused;
  const broken = status.chatbots.filter((one) => one.state === 'problem');
  const problems = problemRows(broken);
  if (p)
    return [
      {
        name: CHATBOT_ROW,
        state: 'fail',
        detail: `Paused for everyone since ${when(p.at)} by ${p.by}: ${pauseReason(p)}. ` + wrote(p),
      },
      ...problems,
    ];
  const alone = pausedAlone(status.pause).map((one): Row => ({
    name: one.name,
    state: 'fail',
    detail: `Paused since ${when(one.paused.at)} by ${one.paused.by}: ${pauseReason(one.paused)}. ${wrote(one.paused)}`,
  }));
  const total = status.chatbots.length;
  const working = status.chatbots.filter((one) => one.state === 'working').length;
  const all = working === total;
  return [
    {
      name: total > 1 ? CHATBOTS_ROW : CHATBOT_ROW,
      state: all ? 'ok' : 'fail',
      detail:
        total > 1
          ? `${all ? `All ${total}` : `${working} of ${total}`} chatbots working.`
          : all
            ? 'Running for all families.'
            : 'Not running for families.',
    },
    ...problems,
    ...alone,
  ];
}

/** The chatbots in the bar's few words, or null when all are working. */
function chatbotText(status: SystemStatus): string | null {
  if (status.pause.paused) return 'Chatbot paused for all families';
  const broken = status.chatbots.filter((one) => one.state === 'problem').map((one) => one.name);
  const alone = pausedAlone(status.pause).map((one) => one.name);
  const said = [
    ...(broken.length ? [`Not working: ${named(broken)}`] : []),
    ...(alone.length ? [`Paused: ${named(alone)}`] : []),
  ];
  return said.join(' · ') || null;
}

/**
 * What the bar and the status panel say: the chatbots for families first (one paused or not working
 * is a failure), then each check. Administrators get every check; everyone else
 * only whether something is wrong, since there is nothing they could do about it. The
 * server decides the colour (status.state), so the two views never disagree.
 */
export function summarise(status: SystemStatus): Summary {
  const chatbots = chatbotRows(status);
  const chatbotsText = chatbotText(status);

  if (!status.health) {
    const broken = status.checks_state === 'fail';
    const rows: Row[] = [
      ...chatbots,
      broken
        ? {
            name: OTHER_ROW,
            state: 'fail',
            detail: 'A system check has failed. Contact the system administrator.',
          }
        : { name: OTHER_ROW, state: 'ok', detail: 'Working.' },
    ];
    const text = chatbotsText ?? (broken ? 'Something is not working' : 'All systems working');
    return { state: status.state, text, rows };
  }

  const { items } = status.health;
  const fails = items.filter((r) => r.state === 'fail').length;
  const warns = items.filter((r) => r.state === 'warn').length;
  const text =
    chatbotsText ??
    (fails
      ? `${fails} ${fails > 1 ? 'problems' : 'problem'}`
      : warns
        ? `Working, ${warns} to check`
        : 'All systems working');
  return { state: status.state, text, rows: [...chatbots, ...items] };
}
