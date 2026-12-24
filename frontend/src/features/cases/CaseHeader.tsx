import { useState, type ReactNode } from 'react';

import type { CaseSummary } from './api';
import { CaseMenu } from './CaseMenu';
import { CheckinNow } from './Checkins';
import { StopControls, type Choosing } from './StopControls';
import { WithdrawControl } from './WithdrawControl';

type Props = {
  c: CaseSummary;
  family: CaseSummary[];
  onOpen: (id: string) => void;
  /** What the case came to, then who it is about. */
  outcome: ReactNode;
  about: ReactNode;
  canStop: boolean;
  canCheckIn: boolean;
  /** Under the actions: lines of this chatbot's own. */
  children?: ReactNode;
};

/** The top of any case: what it came to, who it is about, and what staff can do about it. */
export function CaseHeader({ c, family, onOpen, outcome, about, canStop, canCheckIn, children }: Props) {
  const [choosing, setChoosing] = useState<Choosing>(null);
  const [withdrawing, setWithdrawing] = useState(false);
  const stop = canStop && <StopControls c={c} choosing={choosing} onChoosing={setChoosing} />;
  return (
    <div className="bg-card grid gap-2 rounded-xl border p-3">
      <div className="flex flex-wrap items-center gap-2.5">
        {outcome}
        <span className="min-w-60 flex-1 text-[13px]">{about}</span>
        <div className="ml-auto flex items-center gap-2">
          {canCheckIn && <CheckinNow caseId={c.id} />}
          {!c.stopped_at && stop}
          <CaseMenu c={c} family={family} onOpen={onOpen} onWithdraw={() => setWithdrawing(true)} />
        </div>
      </div>
      {c.stopped_at && stop}
      <WithdrawControl c={c} asking={withdrawing} onAsking={setWithdrawing} />
      {children}
    </div>
  );
}
