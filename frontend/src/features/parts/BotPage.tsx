import { useParams } from 'react-router';

import { FullPageMessage } from '@/components/FullPageMessage';
import { PageHeader } from '@/components/layout/PageHeader';

import { useBotParts } from './api';
import { BotPartView } from './BotPartView';

/** A chatbot's own page from the account menu (/pages/<programme>/<part>). */
export function BotPage() {
  const { programme, part } = useParams();
  const parts = useBotParts();
  if (parts.isPending) return <FullPageMessage title="Loading…" />;
  const found = parts.data?.find((p) => p.where === 'menu' && p.programme === programme && p.id === part);
  if (!found) {
    return (
      <FullPageMessage
        title={parts.isError ? 'Could not open this page' : 'Page not found'}
        detail={parts.error?.message}
        link={{ label: 'Go to Triage Cases', href: '/admin' }}
      />
    );
  }
  return (
    <div className="p-5">
      <PageHeader title={found.title} />
      <BotPartView key={`${found.programme}/${found.id}`} part={found} />
    </div>
  );
}
