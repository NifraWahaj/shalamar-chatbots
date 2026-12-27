import { MoreVerticalIcon } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useCurrentUser } from '@/features/auth/current-user';
import { when } from '@/lib/format';

import type { CaseSummary } from './api';
import { outcomeName, plural } from './logic';

function result(x: CaseSummary): string {
  if (x.state === 'abandoned') return 'left unfinished';
  if (x.state !== 'complete') return 'in progress';
  return outcomeName(x).toLowerCase();
}

type Props = {
  c: CaseSummary;
  family: CaseSummary[];
  onOpen: (id: string) => void;
  onWithdraw: () => void;
};

/**
 * What is needed less often: the family's other conversations, with any chatbot whose cases this
 * account may see, and withdrawing them from the study.
 */
export function CaseMenu({ c, family, onOpen, onWithdraw }: Props) {
  const me = useCurrentUser();
  const others = family.filter((x) => x.id !== c.id);
  const canWithdraw = me.capabilities.withdraw_family && !c.withdrawn_at;
  if (!others.length && !canWithdraw) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="outline" aria-label={`Case actions for ${c.case_number}`}>
          <MoreVerticalIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {others.length > 0 && (
          <DropdownMenuGroup className="max-h-64 overflow-y-auto">
            <DropdownMenuLabel>{plural(others.length, 'other conversation')}</DropdownMenuLabel>
            {others.map((x) => (
              <DropdownMenuItem key={x.id} onSelect={() => onOpen(x.id)}>
                {x.case_number} · {x.patient} · {when(x.last_at)} · {result(x)}
              </DropdownMenuItem>
            ))}
          </DropdownMenuGroup>
        )}
        {others.length > 0 && canWithdraw && <DropdownMenuSeparator />}
        {canWithdraw && <DropdownMenuItem onSelect={onWithdraw}>Withdraw from study</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
