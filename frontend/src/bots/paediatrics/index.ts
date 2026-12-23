import type { BotPages } from '@/features/parts/pages';

import { PaediatricCasePage } from './cases/page';
import { ChildrenSection } from './registry/ChildrenSection';

const pages: BotPages = {
  casePage: PaediatricCasePage,
  registrySection: ChildrenSection,
};
export default pages;
