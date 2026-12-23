import type { ComponentType } from 'react';

import type { SectionProps } from '@/features/registry/sections';

import { ChildrenSection } from './paediatrics/registry/ChildrenSection';

/**
 * Each chatbot's own part of a number's page in the Patient Registry, by programme. One with none
 * here gets the shared view (features/registry/PeopleSection.tsx), drawn from what it declares.
 */
export const registrySections: Record<string, ComponentType<SectionProps>> = {
  paediatrics: ChildrenSection,
};
