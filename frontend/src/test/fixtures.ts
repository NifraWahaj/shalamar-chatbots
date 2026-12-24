import type { Schemas } from '@/api/client';

/** Test data in the API's own shapes, so a contract change breaks these at compile time. */
const noJob = { job_title: '', job_title_name: '', job_title_short: '', department: '', rank: 0 };

type Caps = Schemas['Capabilities'];
const none: Caps = {
  view_cases: false,
  act_on_cases: false,
  move_case: false,
  use_registry: false,
  correct_number: false,
  see_alerts: false,
  see_admin_alerts: false,
  take_cases: false,
  review_cases: false,
  record_findings: false,
  prescribe_medicine: false,
  read_audit: false,
  export_audit: false,
  read_audit_patients: false,
  manage_staff: false,
  pause_chatbot: false,
  withdraw_family: false,
  export_study: false,
  all_programmes: false,
  manage_access: false,
  see_system_details: false,
  remove_family: false,
  send_announcements: false,
  view_training: true, // every role may open Help (config/access.yaml)
};
const DOCTOR_CAPS: Partial<Caps> = {
  view_cases: true,
  act_on_cases: true,
  move_case: true,
  see_alerts: true,
  take_cases: true,
  review_cases: true,
  record_findings: true,
  prescribe_medicine: true,
};
const LEAD_CAPS: Partial<Caps> = {
  ...DOCTOR_CAPS,
  pause_chatbot: true,
  send_announcements: true,
  withdraw_family: true,
  export_study: true,
  read_audit: true,
  read_audit_patients: true,
};
const ADMIN_CAPS: Partial<Caps> = {
  all_programmes: true,
  manage_staff: true,
  manage_access: true,
  pause_chatbot: true,
  see_system_details: true,
  see_admin_alerts: true,
  read_audit: true,
  export_audit: true,
  read_audit_patients: true,
  use_registry: true,
  remove_family: true,
};
const caps = (...parts: Partial<Caps>[]): Caps => Object.assign({ ...none }, ...parts) as Caps;

export const adminMe: Schemas['Me'] = {
  id: 'a1',
  username: 'ayesha',
  name: 'Ayesha Admin',
  roles: ['doctor', 'system_admin'],
  role_titles: ['Doctor', 'System Administrator'],
  active: true,
  last_login: '2025-10-24T09:15:00+00:00',
  created_at: '2025-10-01T09:00:00+00:00',
  locked: false,
  programmes: ['paediatrics'],
  every_programme: true,
  ...noJob,
  job_title: 'consultant',
  job_title_name: 'Consultant',
  job_title_short: 'Consultant',
  department: 'Paediatrics',
  rank: 3,
  capabilities: caps(DOCTOR_CAPS, ADMIN_CAPS),
};

export const doctorMe: Schemas['Me'] = {
  ...adminMe,
  id: 'd1',
  username: 'saad',
  name: 'Saad Consultant',
  roles: ['doctor'],
  role_titles: ['Doctor'],
  every_programme: false,
  capabilities: caps(DOCTOR_CAPS),
};

export const leadMe: Schemas['Me'] = {
  ...doctorMe,
  id: 'l1',
  username: 'lubna',
  name: 'Lubna Lead',
  roles: ['programme_lead'],
  role_titles: ['Programme Lead'],
  capabilities: caps(LEAD_CAPS),
};

/** An administrator alone, with no clinical role. */
export const systemAdminMe: Schemas['Me'] = {
  ...adminMe,
  roles: ['system_admin'],
  role_titles: ['System Administrator'],
  capabilities: caps(ADMIN_CAPS),
};

export const viewerMe: Schemas['Me'] = {
  ...adminMe,
  id: 'v1',
  username: 'huma',
  name: 'Huma Head',
  roles: ['viewer'],
  every_programme: false,
  role_titles: ['Viewer'],
  job_title: 'hod',
  job_title_name: 'Head of Department',
  job_title_short: 'HOD',
  rank: 2,
  capabilities: caps({ view_cases: true }),
};

export const frontDeskMe: Schemas['Me'] = {
  ...adminMe,
  id: 'f1',
  username: 'fatima',
  name: 'Fatima Front Desk',
  roles: ['registration_officer'],
  role_titles: ['Registration Officer'],
  every_programme: false,
  ...noJob,
  job_title: 'registration_officer',
  job_title_name: 'Registration Officer',
  job_title_short: 'Registration',
  department: 'Front desk',
  rank: 1,
  capabilities: caps({ use_registry: true }),
};

const member = (m: Schemas['Me']): Schemas['StaffMember'] => {
  const { capabilities: _c, ...rest } = m;
  return rest;
};

export const staffList: Schemas['StaffMember'][] = [
  member(frontDeskMe),
  { ...member(doctorMe), id: 'd2', username: 'old', name: 'Bilal Former', active: false },
  member(adminMe),
  member(doctorMe),
];

/** What Staff Accounts offers, in the shape src/shalamar/roles.py `catalogue` gives. */
export const staffOptions: Schemas['StaffCatalogue'] = {
  roles: [
    { id: 'doctor', title: 'Doctor', description: 'Treats the children.' },
    { id: 'programme_lead', title: 'Programme Lead', description: 'Heads a programme.' },
    { id: 'viewer', title: 'Viewer', description: 'Reads cases.' },
    { id: 'registration_officer', title: 'Registration Officer', description: 'Registers families.' },
    { id: 'system_admin', title: 'System Administrator', description: 'Runs the system.' },
  ],
  job_titles: [
    {
      id: 'hod',
      title: 'Head of Department',
      short: 'HOD',
      department: 'Paediatrics',
      rank: 2,
      roles: ['programme_lead'],
    },
    {
      id: 'consultant',
      title: 'Consultant',
      short: 'Consultant',
      department: 'Paediatrics',
      rank: 3,
      roles: ['doctor'],
    },
    {
      id: 'registration_officer',
      title: 'Registration Officer',
      short: 'Registration',
      department: 'Front desk',
      rank: 1,
      roles: ['registration_officer'],
    },
  ],
};

export const healthy: Schemas['SystemStatus'] = {
  state: 'ok',
  checked_at: '2025-10-25T09:00:00+00:00',
  health: {
    checked_at: '2025-10-25T09:00:00+00:00',
    ok: true,
    items: [
      { name: 'WhatsApp bot', state: 'ok', detail: 'Running.' },
      { name: 'Message delivery', state: 'ok', detail: 'Every message was delivered.' },
    ],
  },
  pause: {
    paused: null,
    chatbots: [{ programme: 'paediatrics', name: 'Paediatrics', paused: null }],
    reasons: [
      { id: 'maintenance', label: 'Planned update or maintenance', needs_note: false },
      { id: 'clinical_rules', label: 'Problem found in a rule or message', needs_note: false },
      { id: 'other', label: 'Other', needs_note: true },
    ],
  },
};

/** The same status as an account without the details sees it (anyone but an administrator). */
export const healthyForStaff: Schemas['SystemStatus'] = { ...healthy, health: null };

export const paused: Schemas['Paused'] = {
  at: '2025-10-25T08:00:00+00:00',
  by: 'Ayesha Admin',
  reason: 'maintenance',
  reason_label: 'Planned update or maintenance',
  note: 'new rules going in',
  wrote: 1,
};

export const number = (
  phone: string,
  extra: Partial<Schemas['FamilyNumber']> = {},
): Schemas['FamilyNumber'] => ({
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

/** What the chatbots declare for the registry: the Paediatrics one, and a small one of another kind. */
export const childForm: Schemas['RegisterForm'] = {
  programme: 'paediatrics',
  name: 'Paediatrics',
  one: 'child',
  many: 'children',
  several: true,
  fields: [
    { id: 'name', label: 'Name', kind: 'text', required: true, options: [] },
    { id: 'dob', label: 'Date of birth', kind: 'date', required: true, options: [] },
    { id: 'mr', label: 'MR number', kind: 'mr', required: false, options: [] },
  ],
  ask_first: ['Do you agree, for your child?', 'کیا آپ متفق ہیں؟'],
  slip_line: ['Paediatrics chatbot on WhatsApp', 'بچوں کا واٹس ایپ چیٹ بوٹ'],
};

export const clinicForm: Schemas['RegisterForm'] = {
  programme: 'clinic',
  name: 'Clinic visits',
  one: 'patient',
  many: 'patients',
  several: false,
  fields: [
    { id: 'name', label: 'Name', kind: 'text', required: true, options: [] },
    { id: 'hospital_no', label: 'MR number', kind: 'mr', required: false, options: [] },
  ],
  ask_first: ['', ''],
  slip_line: ['', ''],
};

export const onNumber = (
  form: Schemas['RegisterForm'],
  extra: Partial<Schemas['NumberProgramme']> = {},
): Schemas['NumberProgramme'] => ({
  ...form,
  on: true,
  consent: 'agreed',
  failed: false,
  people: [],
  same_person: [],
  ...extra,
});

/** A number as the registry opens it: here the Khan family, with the Paediatrics chatbot. */
export const opened = (extra: Partial<Schemas['RegisteredNumber']> = {}): Schemas['RegisteredNumber'] => ({
  phone: '923001112223',
  registered: true,
  state: 'active',
  relation: 'Mother',
  language: 'ur',
  registered_by: 'Saad Consultant',
  registered_at: '2025-10-20T10:00:00+00:00',
  elsewhere: false,
  programmes: [onNumber(childForm)],
  ...extra,
});

export const found: Schemas['FoundNumbers'] = {
  numbers: [
    {
      phone: '923001112223',
      relation: 'Mother',
      registered_at: '2025-10-20T10:00:00+00:00',
      names: ['Hina Khan'],
      needs: 'waiting',
    },
    {
      phone: '923000000101',
      relation: '',
      registered_at: '2025-10-01T10:00:00+00:00',
      names: ['Sara'],
      needs: null,
    },
  ],
  more: false,
};

export const personCode: Schemas['PersonCode'] = {
  ok: true,
  programme: 'paediatrics',
  id: 'c9',
  phone: '923007778889',
  code: '123456',
  qr_url: '',
  code_hours: 24,
  warnings: [],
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
