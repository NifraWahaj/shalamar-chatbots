import type { Schemas } from '@/api/client';

import { chatData, chatMessage, option, step } from './factories';

/** Triage Cases test data, in the API's own shapes. */
export const NOW = new Date('2025-10-25T12:00:00Z').getTime();
const at = (hoursAgo: number) => new Date(NOW - hoursAgo * 3600 * 1000).toISOString();

/** The children's outcomes, as their chatbot declares them. */
export const EMERGENCY: Schemas['Outcome'] = { id: 'emergency', label: 'Emergency', colour: 'red' };
export const SEEN_TODAY: Schemas['Outcome'] = { id: 'seen_today', label: 'Seen today', colour: 'yellow' };
export const HOME_CARE: Schemas['Outcome'] = { id: 'home_care', label: 'Home care', colour: 'green' };
export const paediatrics: Schemas['ProgrammeInfo'] = {
  id: 'paediatrics',
  name: "Child's illness",
  case_prefix: 'P',
  outcomes: [EMERGENCY, SEEN_TODAY, HOME_CARE],
  study: true,
};
/** A made-up programme with more outcomes, two of them in one colour. */
export const clinic: Schemas['ProgrammeInfo'] = {
  id: 'clinic',
  name: 'Clinic',
  case_prefix: 'C',
  outcomes: [
    { id: 'go_now', label: 'Go to emergency', colour: 'red' },
    { id: 'two_days', label: 'Seen within two days', colour: 'orange' },
    { id: 'this_week', label: 'Seen this week', colour: 'yellow' },
    { id: 'next_week', label: 'Seen next week', colour: 'yellow' },
    { id: 'at_home', label: 'Manage at home', colour: 'green' },
    { id: 'advice', label: 'Advice only', colour: 'blue' },
  ],
  study: false,
};

export const summary = (id: string, extra: Partial<Schemas['CaseSummary']> = {}): Schemas['CaseSummary'] => ({
  id,
  programme: 'paediatrics',
  case_number: 'P-0001',
  family: 'fam-1',
  who: '•••2223',
  relation: 'Mother',
  patient: 'H.',
  subject: 'c1',
  subject_note: '2 yr',
  progress: '8 answers',
  attention: null,
  state: 'complete',
  outcome: HOME_CARE,
  differs_today: null,
  not_covered: false,
  started_at: at(2),
  last_at: at(2),
  completed_at: at(2),
  stopped_at: null,
  since_stop: 0,
  withdrawn_at: null,
  assignment: null,
  doctor: null,
  ...extra,
});

export const detail: Schemas['CaseDetail'] = {
  id: 'k1',
  patient: { name: 'Hina', mr: 'MR-901', who: '•••2223' },
  on_record: true,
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
      question: 'cough',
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
  colour: null,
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
    node('t:seen_today', 'tier', 'Seen today', 0, 400, { colour: 'yellow' }),
    node('t:emergency', 'tier', 'Emergency', 300, 400, { colour: 'red' }),
  ],
  edges: [{ id: 'e1', source: 'start', target: 'q:cough', label: '', kind: '' }],
};
