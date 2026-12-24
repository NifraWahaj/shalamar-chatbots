import type { Schemas } from '@/api/client';
import { chatData, chatMessage, option, step } from '@/test/factories';
import { childForm } from '@/test/fixtures';

/** Test data for the Paediatrics pages, in the shapes only its own API gives. */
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

const number = (phone: string, extra: Partial<Schemas['FamilyNumber']> = {}): Schemas['FamilyNumber'] => ({
  phone,
  relation: 'Mother',
  state: 'active',
  state_text: 'Active',
  code_expired: false,
  consent: 'agreed',
  ...extra,
});

export const families: Schemas['Family'][] = [
  {
    phone: '923001112223',
    mr: 'MR-901',
    state: 'active',
    state_text: 'Active',
    numbers: [
      number('923001112223'),
      number('923014445556', {
        relation: 'Father',
        state: 'awaiting_otp',
        state_text: 'Waiting for code',
        code_expired: true,
      }),
    ],
    language: 'ur',
    registered_by: 'Saad Consultant',
    registered_at: '2025-10-20T10:00:00+00:00',
    children: [
      {
        id: 'c1',
        name: 'Hina Khan',
        dob: '2024-02-01',
        mr: 'MR-901',
        months: 32,
        on_record: true,
        code_state: 'waiting',
        code_state_text: 'Waiting for code',
        more_mrs: [],
        same_as: null,
        same_as_name: null,
      },
    ],
  },
  {
    phone: '923000000101',
    mr: 'MR-TEST-101',
    state: 'active',
    state_text: 'Active',
    numbers: [number('923000000101', { relation: '' })],
    language: null,
    registered_by: 'test',
    registered_at: '2025-10-01T10:00:00+00:00',
    children: [
      {
        id: 'c3',
        name: 'Sara',
        dob: '2023-08-25',
        mr: 'MR-TEST-102',
        months: 38,
        on_record: true,
        code_state: 'active',
        code_state_text: 'Active',
        more_mrs: [],
        same_as: null,
        same_as_name: null,
      },
    ],
  },
];

/** What it declares for the registry. */
export const paediatricForm: Schemas['RegisterForm'] = {
  ...childForm,
  programme: 'paediatrics',
  name: 'Paediatrics',
  slip_line: ['Paediatrics chatbot on WhatsApp', 'پیڈیاٹرکس واٹس ایپ چیٹ بوٹ'],
};

export const issued: Schemas['CodesIssued'] = {
  ok: true,
  phone: '923007778889',
  code: '123456',
  codes: [
    { phone: '923007778889', relation: 'Mother', code: '123456', child: '', child_id: '', qr_url: '' },
    { phone: '923017778889', relation: 'Father', code: '654321', child: '', child_id: '', qr_url: '' },
  ],
  code_hours: 24,
  warnings: [],
};
