import type { ComponentType } from 'react';

import type { CasePageProps } from '@/features/cases/pages';

import { PaediatricCasePage } from './paediatrics/cases/page';

/**
 * Each chatbot's own view of its cases, by programme. A programme with none here shows its cases in
 * the shared view (features/cases/SharedCaseView.tsx). The chatbots this build has, as the server
 * lists them (src/shalamar/web.py).
 */
export const casePages: Record<string, ComponentType<CasePageProps>> = {
  paediatrics: PaediatricCasePage,
};
