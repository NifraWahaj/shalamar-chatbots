import type { Schemas } from '@/api/client';

import { chatData, chatMessage, option, step } from './factories';

/** Triage Cases test data, in the API's own shapes. */
export const NOW = new Date('2025-10-25T12:00:00Z').getTime();
const at = (hoursAgo: number) => new Date(NOW - hoursAgo * 3600 * 1000).toISOString();

export const summary = (id: string, extra: Partial<Schemas['CaseSummary']> = {}): Schemas['CaseSummary'] => ({
  id,
  programme: 'paediatrics',
  case_number: 'P-0001',
  outcome_label: null,
  needs_review: false,
  family: 'fam-1',
  who: '•••2223',
  relation: 'Mother',
  child: 'H.',
  child_id: 'c1',
  child_months: 30,
  on_record: true,
  mr: null,
  state: 'complete',
  colour: 'green',
  rules_version: '2.0.0+abcd1234',
  differs_today: null,
  not_covered: false,
  escalated: false,
  whatsapp: true,
  started_at: at(2),
  last_at: at(2),
  completed_at: at(2),
  stopped_at: null,
  since_stop: 0,
  cannot_go_at: null,
  answers: 8,
  assignment: null,
  checkin: null,
  doctor: null,
  ...extra,
});

export const detail: Schemas['CaseDetail'] = {
  id: 'k1',
  patient: { name: 'Hina', mr: 'MR-901', who: '•••2223' },
  state: 'complete',
  finished: true,
  outcome: 'yellow',
  rules_version: '2.0.0+abcd1234',
  immunisation: true,
  steps: [
    step({ sign: 'cough', question: 'Cough?', answer: 'Yes', present: true, how: 'Tapped' }),
    step({
      sign: 'fast_breathing',
      question: 'Breaths a minute?',
      answer: '55',
      present: true,
      how: 'Typed',
      quote: '55',
    }),
  ],
  findings: [{ name: 'PNEUMONIA', colour: 'yellow', certain: true }],
  story: {
    headline: { text: 'Seen at Shalamar OPD today', colour: 'yellow', finished: true, settled: true },
    reasons: [
      {
        title: 'Breathing fast',
        text: '55 breaths a minute.',
        page: 'IMNCI p.4',
        clinical: 'Pneumonia',
        colour: 'yellow',
        certain: true,
      },
    ],
    cautious: [],
    age: 30,
  },
  chat: [
    chatMessage({
      direction: 'out',
      kind: 'question',
      text: 'Does your child have a cough?',
      sign: 'cough',
      data: chatData({ options: [option('Yes', 'yes')] }),
    }),
    chatMessage({
      direction: 'in',
      text: 'yes he coughs',
      notes: [{ kind: 'answer', label: 'Cough', value: 'Yes', quote: '' }],
    }),
    chatMessage({
      direction: 'out',
      kind: 'result',
      data: chatData({ colour: 'yellow', header: 'Seen at Shalamar OPD today', action: 'Come to the OPD.' }),
    }),
  ],
  checkins: [],
  moves: [],
  siblings: [],
};

const node = (
  id: string,
  kind: string,
  label: string,
  x: number,
  y: number,
  extra: Partial<Schemas['FlowNode']> = {},
): Schemas['FlowNode'] => ({
  id,
  kind,
  label,
  x,
  y,
  colour: '',
  gate: false,
  page: '',
  clinical: '',
  sign: '',
  ...extra,
});

export const chart: Schemas['Flowchart'] = {
  nodes: [
    node('start', 'start', 'Start', 0, 0),
    node('q:cough', 'question', 'Cough?', 0, 100, { gate: true }),
    node('q:fast_breathing', 'question', 'Fast breathing?', 0, 200),
    node('q:diarrhoea', 'question', 'Diarrhoea?', 300, 100),
    node('c:PNEUMONIA', 'class', 'Pneumonia', 0, 300, { colour: 'yellow' }),
    node('t:yellow', 'tier', 'Seen today', 0, 400, { colour: 'yellow' }),
    node('t:pink', 'tier', 'Emergency', 300, 400, { colour: 'pink' }),
  ],
  edges: [{ id: 'e1', source: 'start', target: 'q:cough', label: '', kind: '' }],
};
