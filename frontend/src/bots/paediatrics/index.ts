import type { BotPages } from '@/features/parts/pages';

import { PaediatricCasePage } from './cases/page';
import { lessons } from './help';
import { ChildrenSection } from './registry/ChildrenSection';

const pages: BotPages = {
  casePage: PaediatricCasePage,
  registrySection: ChildrenSection,
  help: lessons,
};
export default pages;
