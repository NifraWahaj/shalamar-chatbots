import { useQueries } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useLocation } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useProgrammes } from '@/features/staff/programmes';
import { useCurrentUser } from '@/features/auth/current-user';
import { LOOK } from '@/features/cases/colours';
import { ownPages } from '@/features/parts/own';
import { cn } from '@/lib/utils';

import { STAGES, type Lesson, type Stage } from './content';

/** Each chatbot's own lessons under its name, for the staff who work in it. One that fails is left out. */
function useBotHelp(): Stage[] {
  const me = useCurrentUser();
  const mine = useProgrammes().filter((p) => me.capabilities.manage_staff || me.programmes.includes(p.id));
  const loaded = useQueries({
    queries: mine.map((p) => ({
      queryKey: ['bot-help', p.id],
      queryFn: async () => (await ownPages(p.id)).help ?? [],
      staleTime: Infinity,
    })),
  });
  return mine.map((p, i) => ({
    id: p.id,
    title: p.name,
    summary: '',
    lessons: [
      { id: `${p.id}-results`, title: 'Results', needs: [], steps: [], results: p.outcomes },
      ...(loaded[i]?.data ?? []),
    ],
  }));
}

/** Help: the lessons for what this account can do, on one page, each with its own link (#id). */
export function HelpPage() {
  const me = useCurrentUser();
  const hash = useLocation().hash;
  const mine = (l: Lesson) => l.needs.length === 0 || l.needs.some((c) => me.capabilities[c]);
  const stages = [...STAGES, ...useBotHelp()]
    .map((s) => ({ ...s, lessons: s.lessons.filter(mine) }))
    .filter((s) => s.lessons.length);

  // Opened from a page's "?": go straight to its lesson.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [hash, stages.length]);

  return (
    <>
      <PageHeader title="Help" />
      <div className="mx-auto grid max-w-[980px] gap-5 p-5 min-[900px]:grid-cols-[220px_1fr]">
        <nav aria-label="Help topics" className="self-start min-[900px]:sticky min-[900px]:top-5">
          <ol className="grid gap-3 text-[13px]">
            {stages.map((s) => (
              <li key={s.id}>
                <b className="block">{s.title}</b>
                <ul className="mt-0.5 grid">
                  {s.lessons.map((l) => (
                    <li key={l.id}>
                      <a href={`#${l.id}`} className="text-primary inline-block py-1 hover:underline">
                        {l.title}
                      </a>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        </nav>
        <div className="grid gap-5">
          {stages.map((s) => (
            <Card key={s.id} className="gap-3">
              <CardHeader>
                <CardTitle className="text-[15px]">{s.title}</CardTitle>
                {s.summary && <CardDescription className="text-[13px]">{s.summary}</CardDescription>}
              </CardHeader>
              <CardContent className="grid gap-4 text-[13.5px]">
                {s.lessons.map((l) => (
                  <section key={l.id} id={l.id} className="scroll-mt-20 border-b pb-4 last:border-b-0">
                    <h2 className="text-[14px] font-semibold">{l.title}</h2>
                    {l.results && (
                      <ul className="mt-2 grid gap-3">
                        {l.results.map((result) => (
                          <li key={result.id}>
                            <span className={cn('inline-block rounded px-2 py-0.5', LOOK[result.colour].tag)}>
                              {result.label} ({result.colour})
                            </span>
                            {result.told && <p className="mt-1">{result.told}</p>}
                          </li>
                        ))}
                      </ul>
                    )}
                    {l.steps.length > 0 && (
                      <ol className="mt-2 grid list-decimal gap-1 pl-5">
                        {l.steps.map((step) => (
                          <li key={step}>{step}</li>
                        ))}
                      </ol>
                    )}
                    {l.tip && <p className="bg-muted/50 mt-2 rounded-md px-3 py-2 text-[13px]">{l.tip}</p>}
                  </section>
                ))}
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    </>
  );
}
