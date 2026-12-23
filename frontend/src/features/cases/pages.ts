import type { CasePage, CaseSummary } from './api';

/**
 * What the case page gives a chatbot's own view of one of its cases (registered by programme in
 * src/bots/cases.ts): the case in the list, its page as the server sends it, the family's other
 * cases, and the tab named in the address (?tab=…), which the view reads as it likes.
 */
export type CasePageProps = {
  c: CaseSummary;
  detail: CasePage;
  family: CaseSummary[];
  tab: string;
  onTab: (tab: string) => void;
  onOpen: (id: string) => void;
};
