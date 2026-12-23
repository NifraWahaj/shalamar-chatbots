import type { Capability } from '@/features/auth/api';

/**
 * Help for the staff portal: short lessons written from what the staff pages do today, in four
 * groups. Each lesson names what an account must be allowed to do to need it (`needs`: any one
 * of these); an empty list is for everyone. So any role, including one added later, sees the
 * lessons for what it can do, with no list of roles to keep in step.
 */

export type Lesson = { id: string; title: string; needs: Capability[]; steps: string[]; tip?: string };
export type Stage = { id: string; title: string; summary: string; lessons: Lesson[] };

export const STAGES: Stage[] = [
  {
    id: 'start',
    title: '1. Getting started',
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
        id: 'roles',
        title: 'What your account can do',
        needs: [],
        steps: [
          'Your roles show under your name in the account menu (for example Doctor, Front desk).',
          'Doctors see and act on triage cases; Viewers see them read-only.',
          'Front desk registers families and gives them their codes; they do not see clinical records.',
          'System administrators manage accounts, roles and the chatbot service; Communications send hospital announcements.',
        ],
        tip: 'If you need a page you cannot see, ask a system administrator to check your role.',
      },
      {
        id: 'menu',
        title: 'Finding your way',
        needs: [],
        steps: [
          'The green bar holds the main pages: Triage Cases and Patient Registry, if your role allows them.',
          'The account menu holds the rest: administration pages, Hospital announcements and Help. The ? in the green bar opens the help for the page you are on.',
          'The coloured dot in the account menu shows whether the system is working; click it for details.',
        ],
      },
    ],
  },
  {
    id: 'register',
    title: '2. Registering families',
    summary: 'Adding a family, and giving each person their code.',
    lessons: [
      {
        id: 'register-family',
        title: 'Register a family',
        needs: ['use_registry'],
        steps: [
          'Open Patient Registry and press “Register a family”.',
          'Enter the mobile number the family uses on WhatsApp and whose it is. If it is already registered, press “Open it”.',
          'Read each chatbot’s sentence to the family and tick “The family agreed”. Every chatbot needs its own tick.',
          'Fill in what the chatbot asks for, such as a name, date of birth and MR number.',
          'Press “Register and issue code”. If the system warns that someone may already be registered, check before going ahead.',
        ],
        tip: 'Only Shalamar registers people. Families cannot add anyone themselves.',
      },
      {
        id: 'codes',
        title: 'Give each person their code',
        needs: ['use_registry'],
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
        needs: ['use_registry'],
        steps: [
          'Open the family, then use the ⋮ menu beside a person to correct their details, give a new code or add an MR number.',
          'To add another chatbot to a family, open them and press Add beside its name. Stop ends one chatbot and keeps its records.',
          'The ⋮ menu beside the number: Switch off (the chatbot stops answering it), Change chatbot language (only for a family stuck in a language they cannot read), and Correct this number. Remove family, at the bottom, deletes everything (a backup is kept).',
        ],
      },
    ],
  },
  {
    id: 'cases',
    title: '3. Working with cases',
    summary: 'Reading a check, deciding what to do, and staying in contact with the family.',
    lessons: [
      {
        id: 'outcomes',
        title: 'The three results',
        needs: [],
        steps: [
          'Emergency (red): the patient needs to be seen now, and the family is told to come straight in or call 1122.',
          'Clinic visit (amber): the patient should be seen at Shalamar today, and the family is told when.',
          'Home care (green): the family can manage at home, and is told the signs that mean come back.',
        ],
        tip: 'A check where some questions could not be answered is marked cautious, and errs towards being seen.',
      },
      {
        id: 'list',
        title: 'The case list',
        needs: ['view_cases'],
        steps: [
          'Triage Cases opens with a summary: cases needing attention, emergencies today, and recent outcomes.',
          'Each case shows the patient, the time and the result: Emergency, Seen today or Home care.',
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
        needs: ['act_on_cases'],
        steps: [
          'Take the case so others know you are looking after it; mark it reviewed when done.',
          'Stop chatbot if a person should handle the family: choose a ready message (for example “A member of staff will contact you”).',
          'While stopped, the family is told it is not available each time they write; emergencies are still answered.',
          'Message the family directly from the case.',
        ],
      },
    ],
  },
  {
    id: 'safety',
    title: '4. Safety and administration',
    summary: 'Alerts, emergencies, pausing the service, the Audit Log and announcements.',
    lessons: [
      {
        id: 'alerts',
        title: 'Alerts and emergencies',
        needs: ['see_alerts', 'see_admin_alerts'],
        steps: [
          'The bell shows alerts: an emergency result, and anything else a chatbot says a person should look at now.',
          'Emergency words (for example “not breathing”, “fitting now”) always get the emergency message, at any time.',
        ],
        tip: 'If in doubt, phone the family on Shalamar’s line: 042-111 205 205.',
      },
      {
        id: 'pause',
        title: 'Pause the chatbot for everyone',
        needs: ['pause_chatbot'],
        steps: [
          'Chatbot availability pauses the chatbot for every family, with a reason (for example maintenance).',
          'While paused, families are told it is not available, and emergencies are still answered.',
          'Turn it back on from the same page; families who wrote are told once it is back.',
        ],
      },
      {
        id: 'announce',
        title: 'Hospital announcements',
        needs: ['send_announcements'],
        steps: [
          'Open Hospital announcements, choose the type (vaccination campaign, new service, hospital notice, health advice) and write the message.',
          'Choose who it is for: all families, one family, or one person’s family. The page shows how many it reaches now.',
          'WhatsApp only allows a free message within 24 hours of the family’s last message; others are listed as not sent.',
        ],
      },
      {
        id: 'audit',
        title: 'The Audit Log and privacy',
        needs: [],
        steps: [
          'Every sign-in, registration, code, case action and announcement is recorded with who did it and when.',
          'Look only at the cases you need for your work; patient details stay inside Shalamar.',
          'Report anything unexpected (a wrong result, a message that did not arrive) to the project team.',
        ],
      },
    ],
  },
];
