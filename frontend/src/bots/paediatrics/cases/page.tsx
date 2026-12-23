import { FullPageMessage } from '@/components/FullPageMessage';
import { isShared } from '@/features/cases/api';
import type { CasePageProps } from '@/features/cases/pages';

import { CaseView } from './CaseView';

/** A paediatric case on the shared case page: its check, with the conversation or the path tab. */
export function PaediatricCasePage({ c, detail, family, tab, onTab, onOpen }: CasePageProps) {
  if (isShared(detail)) return <FullPageMessage title="Could not open this case" />;
  return (
    <CaseView
      c={c}
      path={detail}
      family={family}
      tab={tab === 'path' ? 'path' : 'chat'}
      onTab={(t) => onTab(t === 'path' ? 'path' : '')}
      onOpen={onOpen}
    />
  );
}
