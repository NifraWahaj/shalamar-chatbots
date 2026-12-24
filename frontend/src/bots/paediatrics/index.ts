import type { BotPages } from '@/features/parts/pages';

import { MoveCase } from './cases/MoveCase';
import { lessons } from './help';
import { ChildrenSection } from './registry/ChildrenSection';

const pages: BotPages = {
  caseExtra: MoveCase,
  registrySection: ChildrenSection,
  help: lessons,
};
export default pages;
