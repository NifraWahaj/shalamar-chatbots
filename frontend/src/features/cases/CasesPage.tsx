import { ChevronLeftIcon, ChevronRightIcon } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';

import { FullPageMessage } from '@/components/FullPageMessage';
import { Button } from '@/components/ui/button';
import { usePageTitle } from '@/lib/use-page-title';
import { cn } from '@/lib/utils';

import { ownOr } from '@/features/parts/own';

import { isShared, recordView, useCase, useCases } from './api';
import { CaseList, type ListOptions } from './CaseList';
import { CaseTabs } from './CaseTabs';
import { HomeView } from './HomeView';
import { familyOf } from './logic';
import type { CasePageProps } from './pages';
import { SharedCaseView } from './SharedCaseView';
import { StudyDownload } from './StudyDownload';

/** The shared view of a case, for a chatbot with none of its own. */
function SharedPage({ detail, ...page }: CasePageProps) {
  if (!isShared(detail)) return <FullPageMessage title="Could not open this case" />;
  return <SharedCaseView detail={detail} {...page} />;
}
const OwnCasePage = ownOr((pages) => pages.casePage, SharedPage);

const FOLD_KEY = 'fold-left';

function readFold(param: string | null): boolean {
  if ((param ?? '').split(',').includes('left')) return true;
  try {
    return Boolean(localStorage.getItem(FOLD_KEY));
  } catch {
    return false;
  }
}

/**
 * Triage Cases: every conversation, what needs a person now, and each case with its
 * conversation, its path through the IMNCI chart, and what staff can do. The open case and
 * tab are in the address (?id=…&tab=path), so a case can be linked to.
 */
export function CasesPage() {
  usePageTitle('Triage Cases');
  const [params, setParams] = useSearchParams();
  const selected = params.get('id');
  const tab = params.get('tab') ?? '';
  const cases = useCases();
  const detail = useCase(selected);
  const [folded, setFolded] = useState(() => readFold(params.get('fold')));
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [options, setOptions] = useState<ListOptions>({
    q: '',
    status: '',
    outcome: '',
    urgent: false,
    byFamily: true,
    follow: false,
    showFilters: false,
  });
  const recorded = useRef<string | null>(null);

  const open = useCallback(
    (id: string, keepFollow = false) => {
      if (!keepFollow) setOptions((o) => ({ ...o, follow: false }));
      setParams((p) => {
        const next = new URLSearchParams(p);
        next.set('id', id);
        next.delete('part');
        return next;
      });
    },
    [setParams],
  );

  const setParam = (name: string, value: string) =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      if (value) next.set(name, value);
      else next.delete(name);
      return next;
    });

  // Opening a case is recorded once per case opened (not on every refresh).
  useEffect(() => {
    if (!selected || recorded.current === selected) return;
    recorded.current = selected;
    void recordView(selected).catch(() => {
      /* a case that does not exist shows its own message */
    });
  }, [selected]);

  // A case opened from a link: show its family's other conversations.
  const list = cases.data;
  const picked = list?.find((c) => c.id === selected);
  useEffect(() => {
    if (picked && list && list.filter((x) => familyOf(x) === familyOf(picked)).length > 1) {
      setExpanded((e) => (e.has(picked.family) ? e : new Set(e).add(picked.family)));
    }
  }, [picked, list]);

  // Follow live: each new conversation opens as it starts.
  const newest = list?.[0]?.id;
  useEffect(() => {
    if (options.follow && newest && newest !== selected) open(newest, true);
  }, [options.follow, newest, selected, open]);

  const fold = (on: boolean) => {
    setFolded(on);
    try {
      localStorage.setItem(FOLD_KEY, on ? '1' : '');
    } catch {
      /* remembered for this visit only */
    }
  };

  return (
    <div
      className={cn(
        'grid min-h-[calc(100vh-56px)]',
        folded ? 'grid-cols-[40px_minmax(0,1fr)]' : 'md:grid-cols-[340px_minmax(0,1fr)]',
      )}
    >
      <h1 className="sr-only">Triage Cases</h1>
      {folded ? (
        <button
          type="button"
          onClick={() => fold(false)}
          title="Show conversations"
          className="bg-card text-muted-foreground flex flex-col items-center gap-2 border-r pt-3 text-xs"
        >
          <ChevronRightIcon className="size-4" />
          <b className="[writing-mode:vertical-rl]">Conversations</b>
        </button>
      ) : (
        <aside
          aria-label="Conversations"
          className="bg-card max-h-[calc(100vh-56px)] overflow-y-auto border-r md:sticky md:top-0"
        >
          <div className="flex items-center justify-between border-b px-3 py-2">
            <h2 className="font-semibold">Conversations</h2>
            <span className="flex items-center gap-1">
              <StudyDownload />
              <Button
                variant="ghost"
                size="icon"
                className="size-7"
                aria-label="Collapse conversations"
                title="Collapse conversations"
                onClick={() => fold(true)}
              >
                <ChevronLeftIcon />
              </Button>
            </span>
          </div>
          {cases.isPending ? (
            <p className="text-muted-foreground p-4 text-center text-[13px]">Loading…</p>
          ) : cases.isError ? (
            <p role="alert" className="text-destructive p-4 text-[13px]">
              {cases.error.message}
            </p>
          ) : (
            <CaseList
              cases={cases.data}
              selected={selected}
              expanded={expanded}
              options={options}
              onOptions={(o) => setOptions((x) => ({ ...x, ...o }))}
              onSelect={(id) => open(id)}
              onToggleFamily={(f) =>
                setExpanded((e) => {
                  const next = new Set(e);
                  if (next.has(f)) next.delete(f);
                  else next.add(f);
                  return next;
                })
              }
            />
          )}
        </aside>
      )}
      <div className="min-w-0 p-5">
        {!selected ? (
          list && (
            <HomeView
              cases={list}
              onOpen={(id) => open(id)}
              onFilter={(status, outcome) =>
                setOptions((o) => ({ ...o, status, outcome, showFilters: true }))
              }
            />
          )
        ) : detail.isError ? (
          <FullPageMessage title="Could not open this case" detail={detail.error.message} />
        ) : !detail.data || !picked ? (
          <p className="text-muted-foreground">Loading…</p>
        ) : (
          <CaseTabs
            key={picked.id}
            c={picked}
            part={params.get('part') ?? ''}
            onPart={(id) => setParam('part', id)}
          >
            <OwnCasePage
              programme={picked.programme}
              c={picked}
              detail={detail.data}
              family={(list ?? []).filter((x) => familyOf(x) === familyOf(picked))}
              tab={tab}
              onTab={(t) => setParam('tab', t)}
              onOpen={(id) => open(id)}
            />
          </CaseTabs>
        )}
      </div>
    </div>
  );
}
