import type { Lesson } from '@/features/help/content';

/** Help for what only the Paediatrics chatbot has, shown under its name on the Help page. */
export const lessons: Lesson[] = [
  {
    id: 'paediatrics-register',
    title: 'Register a child',
    needs: ['use_registry'],
    steps: [
      'The chatbot covers children aged 2 months to 5 years.',
      'Enter each child’s name, date of birth and MR number if known. Each child has their own code.',
      '“Same child as” only links the two records: nothing is deleted or merged.',
    ],
  },
  {
    id: 'paediatrics-case',
    title: 'Read a child’s case',
    needs: ['view_cases', 'record_findings'],
    video: true,
    steps: [
      'Every check ends in exactly one of the three results, decided by the Pakistan IMNCI chart booklet (2019) and nothing else.',
      'Path shows the route through the IMNCI questions; “Why” names the rule and opens the exact booklet page.',
      'The parent’s own first message is kept beside the result, and never changes it.',
      'A “not sure” answer to a danger sign is treated as an emergency, in a check and in a check-in. In a check, so is “not sure” about any other sign where a “yes” would be an emergency.',
      'Record your own triage and findings in the clinical assessment box, so the study can compare them.',
    ],
    tip: 'A check where some questions could not be answered lists what was treated as possible, and errs towards being seen.',
  },
  {
    id: 'paediatrics-emergency-words',
    title: 'Emergency words',
    needs: ['see_alerts', 'see_admin_alerts', 'act_on_cases', 'pause_chatbot'],
    steps: [
      'Once a family’s code is accepted, emergency words (for example “not breathing”, “fitting now”) get the emergency message at once, and staff an alert.',
      'Not while the chatbot is stopped for the family, paused, or waiting for a new code: they get only its standard reply, and staff get no emergency alert.',
    ],
  },
  {
    id: 'paediatrics-follow-up',
    title: 'Check-ins and medicines',
    needs: ['act_on_cases', 'prescribe_medicine'],
    steps: [
      'Send a check-in now instead of waiting for its time, or add a medicine follow-up with dose reminders.',
      'The bell also shows a family who cannot get to hospital, a check-in that is worse, and a family that went quiet.',
    ],
  },
  {
    id: 'paediatrics-move-check',
    title: 'Move a check to another child',
    needs: ['move_case'],
    steps: [
      'If a parent answered about a different child in the family, open the case and choose “This check is not about …?”.',
      'Pick the right child. The case moves to them, and the case shows who moved it and when.',
    ],
  },
];
