import type { Capability } from '@/features/auth/api';

/**
 * Help for the staff portal: one short lesson per task that needs showing; each chatbot
 * adds its own lessons (frontend/src/bots/<programme>/help.ts). Each lesson names what an account
 * must be allowed to do to need it (`needs`: any one of these); an empty list is for everyone. So
 * any role, including one added later, sees the lessons for what it can do, with no list of roles
 * to keep in step. HelpPage.test.tsx fails if a new permission or page is listed nowhere here.
 */

export type Lesson = {
  id: string;
  title: string;
  needs: Capability[];
  steps: string[];
  tip?: string;
  /** A short video of the task: help-videos/<id>.mp4. Its Watch button shows once the file is there. */
  video?: boolean;
};
export type Stage = { id: string; title: string; summary: string; lessons: Lesson[] };

export const STAGES: Stage[] = [
  {
    id: 'general',
    title: 'General',
    summary: '',
    lessons: [
      {
        id: 'register-family',
        title: 'Register a family',
        needs: ['use_registry'],
        video: true,
        steps: [
          'Open Patient Registry and press “Register a family”.',
          'Enter the family’s WhatsApp number and whose it is.',
          'Read each chatbot’s sheet to the family and tick “The family agreed”. Tick the study only if they say yes.',
          'Fill in the details (MR number only if there is one), then press “Register and issue code”.',
        ],
      },
      {
        id: 'codes',
        title: 'Give each person their code',
        needs: ['use_registry'],
        video: true,
        steps: [
          'The 6-digit code is shown once. The family sends it on WhatsApp from the registered number.',
          'It works once, within 24 hours. If it is lost or expires, use New code.',
        ],
      },
      {
        id: 'assess',
        title: 'Record a clinician assessment',
        needs: ['record_findings'],
        steps: [
          'Examine the patient first. Open Clinician Assessment: today’s patients are listed on the left, with those still pending first.',
          'Select the patient, then choose the clinician triage, the outcome at the hospital if known, and enter your findings.',
          'The chatbot result is never shown on this page. To change an assessment you recorded yourself, select the patient and then Edit.',
        ],
      },
      {
        id: 'act',
        title: 'Act on a case',
        needs: ['act_on_cases', 'take_cases', 'review_cases'],
        video: true,
        steps: [
          'Take the case so others know you are looking after it.',
          'To write to the family, press Stop chatbot (it stops at once), then message them. Resume hands them back.',
          'Mark the case reviewed when done.',
        ],
      },
      {
        id: 'pause',
        title: 'Pause the chatbot for everyone',
        needs: ['pause_chatbot'],
        video: true,
        steps: [
          'Open Chatbot availability, choose a reason and pause.',
          'While paused, emergencies are not detected. Turn it back on from the same page.',
        ],
      },
      {
        id: 'announce',
        title: 'Hospital announcements',
        needs: ['send_announcements'],
        video: true,
        steps: [
          'Open Hospital announcements and write the message.',
          'Only families who wrote in the last 24 hours receive it; others are listed as not sent.',
        ],
      },
      {
        id: 'staff',
        title: 'Staff accounts and roles',
        needs: ['manage_staff', 'manage_access'],
        video: true,
        steps: [
          'Staff Accounts: add a staff member, change their roles, or Deactivate them when they leave.',
          'Roles and permissions: change what a role allows, then Review and save.',
        ],
      },
    ],
  },
];

/** Permissions deliberately without a lesson: the page or button explains itself. */
export const NO_LESSON: Capability[] = [
  'view_training',
  'all_programmes',
  'see_system_details',
  'see_admin_alerts',
  'see_alerts',
  'correct_number',
  'remove_family',
  'withdraw_family',
  'read_audit',
];

/** The lesson the ? in the green bar opens, for each portal page; '' for a page with none. */
export const PAGE_HELP: Record<string, string> = {
  '/admin': 'act',
  '/assess': 'assess',
  '/families': 'register-family',
  '/announcements': 'announce',
  '/availability': 'pause',
  '/audit': '',
  '/staff': 'staff',
  '/access': 'staff',
  '/help': '',
};
