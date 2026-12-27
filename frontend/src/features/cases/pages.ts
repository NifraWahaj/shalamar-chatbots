import type { CaseDetail, CaseSummary } from './api';

/** What the case page is given: the case in the list, its page as the server sends it, the family's other
 * cases, and the tab named in the address (?tab=…). */
export type CasePageProps = {
  c: CaseSummary;
  detail: CaseDetail;
  family: CaseSummary[];
  tab: string;
  onTab: (tab: string) => void;
  onOpen: (id: string) => void;
};

/** What a chatbot's own addition to its cases is given (`caseExtra`, features/parts/pages.ts). */
export type CaseExtraProps = Pick<CasePageProps, 'c' | 'detail'>;
