import type { Schemas } from '@/api/client';

import { chatData, chatMessage, option } from './factories';

/** Triage Cases test data, in the API's own shapes. */
export const NOW = new Date('2025-10-25T12:00:00Z').getTime();
const at = (hoursAgo: number) => new Date(NOW - hoursAgo * 3600 * 1000).toISOString();

/** A made-up programme with no folder of its own in src/bots, so its cases show on the shared pages. */
export const EMERGENCY: Schemas['Outcome'] = { id: 'emergency', label: 'Emergency', colour: 'red' };
export const SEEN_TODAY: Schemas['Outcome'] = { id: 'seen_today', label: 'Seen today', colour: 'yellow' };
export const HOME_CARE: Schemas['Outcome'] = { id: 'home_care', label: 'Home care', colour: 'green' };
export const sample: Schemas['ProgrammeInfo'] = {
  id: 'sample',
  name: 'Sample',
  case_prefix: 'S',
  outcomes: [EMERGENCY, SEEN_TODAY, HOME_CARE],
  study: true,
};
/** Another, with more outcomes, two of them in one colour. */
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
  programme: 'sample',
  case_number: 'S-0001',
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

export const link = '/sources/sample/protocol#page=4';
/** A case of any chatbot, as the shared case page shows it. */
export const shared: Schemas['CaseDetail'] = {
  id: 'S-0001',
  programme: 'sample',
  programme_name: 'Sample',
  case_number: 'S-0001',
  state: 'finished',
  outcome: { id: 'go_now', label: 'Go to emergency', colour: 'red' },
  patient: { name: 'Zara Testname', mr: null, who: '•••2223' },
  started_at: '2025-10-25T09:00:00Z',
  last_at: '2025-10-25T09:05:00Z',
  told: '',
  about: [],
  cautious: [],
  sections: [],
  rules_version: '2026.1',
  reasons: [
    {
      title: 'Three days',
      text: 'Longer than two.',
      colour: 'red',
      source: 'Clinic protocol',
      page: 4,
      link,
    },
    { title: 'By the book', text: '', colour: null, source: 'A book', page: 9, link: null },
  ],
  conversation: [
    chatMessage({
      direction: 'out',
      text: 'How many days?',
      question: 'days',
      data: chatData({ image: 'sample/look.jpg', options: [option('One day', 'd1')] }),
    }),
    chatMessage({ direction: 'in', text: 'Two of them' }),
  ],
  route: null,
  questions: {
    days: {
      question: 'How many days?',
      records: 'how long it has lasted',
      who: '',
      rules: [
        {
          name: 'Seen today',
          outcome: { id: 'today', label: 'Come today', colour: 'yellow' },
          source: 'Clinic protocol',
          page: 4,
          link,
        },
      ],
      documents: [{ name: 'Clinic protocol', pages: [{ page: 4, link }] }],
    },
  },
  checkins: [],
  can_check_in: false,
  staff_messages: [],
  can_stop: false,
  reminders: false,
  study: false,
  stopped: false,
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
