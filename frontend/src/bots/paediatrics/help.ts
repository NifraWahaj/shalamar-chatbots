import type { Lesson } from '@/features/help/content';

/** Help for what only the Paediatrics chatbot has, shown under its name on the Help page. */
export const lessons: Lesson[] = [
  {
    id: 'paediatrics-case',
    title: 'Read a child’s case',
    needs: ['view_cases'],
    video: true,
    steps: [
      'The result comes only from the IMNCI chart booklet. “Why” names the rule and opens its page.',
      'The doctor’s own triage shows in the clinical assessment box once a Study Assessor has recorded it.',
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
      'If a parent answered about a different child, open the case and choose “This check is not about …?”.',
      'Pick the right child. The case moves to them and shows who moved it and when.',
    ],
  },
];
