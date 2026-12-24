import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

import { Message } from '@/features/cases/ChatMessage';
import { Checkins } from '@/features/cases/Checkins';
import { LOOK } from '@/features/cases/colours';
import { DoctorBox } from '@/features/cases/DoctorBox';
import { plural } from '@/features/cases/logic';
import { Reason } from '@/features/cases/Reason';

import type { CaseDetail, CaseSummary } from './api';
import { SHOWN_IN } from './colours';
import { HelpButton } from './GuidelineHelp';

function Heading({ children }: { children: string }) {
  return (
    <h2 className="text-muted-foreground mt-4 mb-1.5 text-[11px] font-bold tracking-wider uppercase first:mt-0">
      {children}
    </h2>
  );
}

/** The outcome, why (with the booklet page), and any check-in. */
function Summary({ path, onPath }: { path: CaseDetail; onPath: () => void }) {
  const s = path.story;
  return (
    <aside aria-label="Summary" className="bg-card self-start rounded-xl border p-3 text-[13px]">
      <div
        className={cn(
          'rounded-lg px-3 py-2',
          path.finished ? LOOK[SHOWN_IN[path.outcome]].tag : 'bg-muted text-muted-foreground',
        )}
      >
        <span className="block text-[11px] font-bold tracking-wider uppercase">
          {path.finished ? 'Outcome' : 'In progress'}
        </span>
        <b>{path.finished ? s.headline.text : `${plural(path.steps.length, 'answer')} so far`}</b>
      </div>

      <Heading>Why</Heading>
      {path.finished && s.reasons.length > 0 ? (
        s.reasons.map((r) => (
          <Reason key={r.title} title={r.title} text={r.text} colour={SHOWN_IN[r.colour]}>
            {r.page} · {r.clinical}
          </Reason>
        ))
      ) : (
        <p className="text-muted-foreground">
          {path.finished
            ? 'No signs requiring more than home care.'
            : `No outcome recorded. ${plural(path.steps.length, 'answer')} so far.`}
        </p>
      )}
      {path.finished && s.cautious.length > 0 && (
        <>
          <Heading>Cautious</Heading>
          {s.cautious.map((r) => (
            <div key={r.title} className="bg-warning-bg mb-2 rounded-md px-2.5 py-1.5">
              <b>{r.title}</b>
              <p>{r.text}</p>
              <p className="text-muted-foreground text-xs">{r.page}</p>
            </div>
          ))}
        </>
      )}

      {path.checkins.length > 0 && (
        <>
          <Heading>Check-in</Heading>
          <Checkins checkins={path.checkins} />
        </>
      )}

      <Button variant="link" className="mt-2 h-auto px-0" onClick={onPath}>
        See the full path →
      </Button>
    </aside>
  );
}

/** The conversation as the family had it, with a summary beside it. */
export function ConversationPane({
  c,
  path,
  onPath,
}: {
  c: CaseSummary;
  path: CaseDetail;
  onPath: () => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div>
        <div role="log" aria-label="Conversation" className="space-y-1.5 rounded-xl bg-[#efeae2] p-3">
          {path.chat.length ? (
            path.chat.map((m, i) => (
              <Message key={i} m={m} help={m.question && <HelpButton sign={m.question} />} />
            ))
          ) : (
            <p className="text-muted-foreground p-4 text-center">
              No messages recorded for this conversation.
            </p>
          )}
        </div>
        <DoctorBox c={c} />
      </div>
      <Summary path={path} onPath={onPath} />
    </div>
  );
}
