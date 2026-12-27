import type { ReactNode } from 'react';

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useBotParts } from '@/features/parts/api';
import { BotPartView } from '@/features/parts/BotPartView';

import type { CaseSummary } from './api';

type Props = { c: CaseSummary; part: string; onPart: (id: string) => void; children: ReactNode };

/** A case, with a tab beside it for each part its chatbot adds (plug.Part). With none, the case alone. */
export function CaseTabs({ c, part, onPart, children }: Props) {
  const parts = (useBotParts().data ?? []).filter((p) => p.where === 'case' && p.programme === c.programme);
  if (parts.length === 0) return children;
  const open = parts.some((p) => p.id === part) ? part : 'case';
  return (
    <Tabs value={open} onValueChange={(id) => onPart(id === 'case' ? '' : id)}>
      <TabsList>
        <TabsTrigger value="case">Case</TabsTrigger>
        {parts.map((p) => (
          <TabsTrigger key={p.id} value={p.id}>
            {p.title}
          </TabsTrigger>
        ))}
      </TabsList>
      <TabsContent value="case">{children}</TabsContent>
      {parts.map((p) => (
        <TabsContent key={p.id} value={p.id}>
          <BotPartView part={p} caseId={c.id} />
        </TabsContent>
      ))}
    </Tabs>
  );
}
