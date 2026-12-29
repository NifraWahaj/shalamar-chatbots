import type { Schemas } from '@/api/client';
import type { Capability } from '@/features/auth/api';

/**
 * Help for the staff portal: one short lesson per task, in four groups under General; each chatbot
 * adds its own lessons (frontend/src/bots/<programme>/help.ts). Each lesson names what an account
 * must be allowed to do to need it (`needs`: any one of these); an empty list is for everyone. So
 * any role, including one added later, sees the lessons for what it can do, with no list of roles
 * to keep in step. HelpPage.test.tsx fails if a permission or a portal page has no lesson.
 */

export type Lesson = {
  id: string;
  title: string;
  needs: Capability[];
  steps: string[];
  tip?: string;
  results?: Schemas['ProgrammeOutcome'][];
  /** A short video of the task: help-videos/<id>.mp4. Its Watch button shows once the file is there. */
  video?: boolean;
};
export type Stage = { id: string; title: string; summary: string; lessons: Lesson[] };

export const STAGES: Stage[] = [
  {
    id: 'start',
    title: 'Getting started',
    summary: 'Signing in, what your account can do, and finding your way around.',
    lessons: [
      {
        id: 'signin',
        title: 'Sign in and sign out',
        needs: [],
        steps: [
          'Open the staff portal and sign in with the username and password IT gave you.',
          'Five wrong passwords lock the account for a while: ask IT if you are locked out.',
          'Sign out from the account menu (your initials, top right) when you leave a shared computer.',
        ],
        tip: 'Never share your password. Every action is recorded in the Audit Log under your name.',
      },
      {
        id: 'menu',
        title: 'Portal navigation',
        needs: [],
        steps: [
          'The green bar links to Triage Cases and Patient Registry when your role allows them.',
          'The account menu includes administration pages, Hospital announcements and Help. The ? in the green bar opens Help for the current page.',
          'The coloured status indicator in the account menu shows whether the system is working. Select it for details.',
        ],
      },
    ],
  },
  {
    id: 'register',
    title: 'Registering families',
    summary: 'Adding a family, and giving each person their code.',
    lessons: [
      {
        id: 'register-family',
        title: 'Register a family',
        needs: ['use_registry'],
        video: true,
        steps: [
          'Open Patient Registry and press “Register a family”.',
          'Enter the mobile number the family uses on WhatsApp and whose it is. If it is already registered, press “Open it”.',
          'Read each chatbot’s sheet to the family, in their language, and tick “The family agreed”. Every chatbot needs its own tick. Tick the study question only if the family says yes to it.',
          'Fill in what the chatbot asks for, such as a name and date of birth, and the MR number if there is one.',
          'Press “Register and issue code”. If the system warns that someone may already be registered, check before going ahead.',
        ],
        tip: 'Only Shalamar registers people. Families cannot add anyone themselves.',
      },
      {
        id: 'codes',
        title: 'Give each person their code',
        needs: ['use_registry'],
        video: true,
        steps: [
          'After registering, each person’s 6-digit code is shown once. Read it out or copy it for the family.',
          'The family sends the code to Shalamar on WhatsApp from the registered number. It works only from that number.',
          'The code lasts 24 hours and works once. The chatbot then says the code is accepted, and starts.',
          'The list shows codes waiting or expired and today’s families. Search for anyone else by number, name or MR, then click the family to open it.',
        ],
        tip: 'Codes are never shown again. If one is lost or expires, use New code on that person.',
      },
      {
        id: 'records',
        title: 'Keep records right',
        needs: ['use_registry', 'correct_number', 'remove_family'],
        steps: [
          'Open the family, then use the ⋮ menu beside a person to correct their details, give a new code or add an MR number.',
          'To add another chatbot to a family, open them and press Add beside its name. Stop ends one chatbot and keeps its records.',
          'The ⋮ menu beside the number: Switch off (the chatbot stops answering it), Change chatbot language (only for a family stuck in a language they cannot read), and Correct this number, for Registration Officers.',
          'Remove family, at the bottom, deletes everything (a backup is kept). Only a System Administrator sees it.',
        ],
      },
    ],
  },
  {
    id: 'cases',
    title: 'Working with cases',
    summary: 'Reading a check, deciding what to do, and staying in contact with the family.',
    lessons: [
      {
        id: 'list',
        title: 'The case list',
        needs: ['view_cases'],
        steps: [
          'Triage Cases opens with a summary: cases needing attention, emergencies today, and recent outcomes.',
          'Each case shows the patient, the time and the result.',
          'Use the search and filters to find a patient by name, MR or the last digits of the number.',
        ],
      },
      {
        id: 'read',
        title: 'Read a case',
        needs: ['view_cases'],
        steps: [
          'Conversation shows what the family wrote and every question and answer.',
          'The case also shows what the chatbot decided and why. What else is on it depends on the chatbot: see its own part of this page.',
        ],
        tip: 'The chatbot does not diagnose. It works out how urgently the patient should be seen.',
      },
      {
        id: 'act',
        title: 'Act on a case',
        needs: ['act_on_cases', 'take_cases', 'review_cases'],
        video: true,
        steps: [
          'Take the case so others know you are looking after it; mark it reviewed when done, with a note if you wish.',
          'Stop chatbot if a person should handle the family. It stops at once and the family is told it is not available; you can also send a ready message (for example “A member of staff will contact you”).',
          'If the family uses more than one chatbot, choose to stop only this one or all of them. You can only stop the chatbots you work in.',
          'While stopped, the family is told it is not available each time they write.',
          'Message the family directly from the case. Resume hands the family back to the chatbot.',
        ],
      },
    ],
  },
  {
    id: 'safety',
    title: 'Safety and administration',
    summary: 'Alerts, emergencies, pausing the service, the Audit Log and announcements.',
    lessons: [
      {
        id: 'alerts',
        title: 'Alerts and emergencies',
        needs: ['see_alerts', 'see_admin_alerts', 'use_registry'],
        steps: [
          'The bell shows alerts: an emergency result, and anything else a chatbot says a person should look at now.',
          'System alerts, such as a chatbot that is switched off or running late, go to System Administrators.',
          'If a message fails for a number that no chatbot is known for, registration staff get an alert with the full number, to phone it.',
        ],
        tip: 'If in doubt, phone the family on Shalamar’s line: 042-111 205 205.',
      },
      {
        id: 'pause',
        title: 'Pause the chatbot for everyone',
        needs: ['pause_chatbot'],
        video: true,
        steps: [
          'Chatbot availability pauses the chatbot for every family, with a reason (for example maintenance).',
          'With more than one chatbot, choose one of those you work in. Only staff who work in every chatbot can pause all of them.',
          'While paused, families are told it is not available.',
          'Turn it back on from the same page; families who wrote are told once it is back.',
        ],
      },
      {
        id: 'announce',
        title: 'Hospital announcements',
        needs: ['send_announcements'],
        video: true,
        steps: [
          'Open Hospital announcements, add a heading if you want one, and write the message.',
          'With more than one chatbot, choose who it is for: all families, or the families of a chatbot you work in. The page shows how many it reaches now.',
          'WhatsApp only allows a free message within 24 hours of the family’s last message; others are listed as not sent.',
        ],
      },
      {
        id: 'study',
        title: 'The study',
        needs: ['withdraw_family', 'export_study'],
        steps: [
          'If a family asks to stop taking part, open their case and choose Withdraw from study in its ⋮ menu. It cannot be undone from there.',
          'Study data, above the conversations, downloads a chatbot’s case data without names or phone numbers. Families who withdrew are left out.',
        ],
      },
      {
        id: 'audit',
        title: 'The Audit Log',
        needs: ['read_audit', 'export_audit', 'read_audit_patients'],
        steps: [
          'Every sign-in, registration, code, case action and announcement is recorded with who did it and when.',
          'The Audit Log shows System Administrators case numbers and family references, not patients’ names, numbers or notes. Programme Leads see those details for their own programmes.',
          'Export (CSV) downloads the entries shown, for those allowed to export it.',
        ],
      },
      {
        id: 'privacy',
        title: 'Privacy',
        needs: [],
        steps: [
          'Every action you take is recorded in the Audit Log under your name.',
          'Look only at the cases you need for your work; patient details stay inside Shalamar.',
          'Report anything unexpected (a wrong result, a message that did not arrive) to the project team.',
        ],
      },
      {
        id: 'staff',
        title: 'Staff accounts and roles',
        needs: ['manage_staff', 'manage_access'],
        video: true,
        steps: [
          'Staff Accounts: fill in “Add a staff member”, including the job title and programmes, and check the roles it starts with.',
          'In the list, Change beside someone’s roles sets their roles and programmes. Reset password and Deactivate are on the right; Deactivate when they leave.',
          'Roles and permissions: each role lists what it allows. Use Add role, or change what a role allows, then Review and save.',
        ],
        tip: 'Give each person only the roles their work needs.',
      },
    ],
  },
];

/** Permissions no lesson is for: what they give is explained where it shows. */
export const NO_LESSON: Capability[] = ['view_training', 'all_programmes', 'see_system_details'];

/** Which lesson the ? in the green bar opens on each portal page. */
export const PAGE_HELP: Record<string, string> = {
  '/admin': 'list',
  '/families': 'register-family',
  '/announcements': 'announce',
  '/availability': 'pause',
  '/audit': 'audit',
  '/staff': 'staff',
  '/access': 'staff',
  '/help': '',
};
