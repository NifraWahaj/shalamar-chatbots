import { useQueries, useQuery } from '@tanstack/react-query';
import { PlayIcon } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { programmesOf, useProgrammes } from '@/features/staff/programmes';
import { useCurrentUser } from '@/features/auth/current-user';
import { LOOK } from '@/features/cases/colours';
import { ownPages } from '@/features/parts/own';
import { cn } from '@/lib/utils';

import { STAGES, type Lesson, type Stage } from './content';

/** A top-level part of the page: General, then one per chatbot. */
type Section = { id: string; title: string; groups: Stage[] };

/** Each chatbot's own lessons under its name, for the staff who work in it. One that fails is left out. */
function useBotHelp(): Section[] {
  const me = useCurrentUser();
  const mine = programmesOf(me, useProgrammes());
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
    groups: [
      {
        id: `${p.id}-tasks`,
        title: p.name,
        summary: '',
        lessons: [
          { id: `${p.id}-results`, title: 'Results', needs: [], steps: [], results: p.outcomes },
          ...(loaded[i]?.data ?? []),
        ],
      },
    ],
  }));
}

/** Where a lesson's video is kept: help-videos/<id>.mp4, with captions in <id>.vtt beside it. */
const videoUrl = (id: string, kind: 'mp4' | 'vtt' = 'mp4') => `/help-videos/${id}.${kind}`;

/** The Watch button, once the lesson's video has been added; nothing before then. */
function LessonVideo({ lesson }: { lesson: Lesson }) {
  const [open, setOpen] = useState(false);
  const there = useQuery({
    queryKey: ['help-video', lesson.id],
    queryFn: async () => (await fetch(videoUrl(lesson.id), { method: 'HEAD' })).ok,
    staleTime: Infinity,
    retry: false,
  });
  if (!there.data) return null;
  if (!open)
    return (
      <Button size="sm" variant="outline" className="mt-2" onClick={() => setOpen(true)}>
        <PlayIcon /> Watch
      </Button>
    );
  return (
    <video
      controls
      autoPlay
      preload="metadata"
      className="mt-2 w-full max-w-[640px] rounded-md border"
      aria-label={`Video: ${lesson.title}`}
    >
      <source src={videoUrl(lesson.id)} type="video/mp4" />
      <track kind="captions" src={videoUrl(lesson.id, 'vtt')} srcLang="en" label="English" default />
    </video>
  );
}

/** Who you are signed in as, your roles and chatbots: all from your account, nothing typed here. */
function YourAccess() {
  const me = useCurrentUser();
  const chatbots = programmesOf(me, useProgrammes()).map((p) => p.name);
  return (
    <Card id="your-access" className="scroll-mt-20 gap-3">
      <CardHeader>
        <CardTitle className="text-[15px]">Your access</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-1 text-[13.5px]">
        <p>
          Roles: <b>{me.role_titles.join(', ') || 'none'}</b>
        </p>
        <p>
          Chatbots: <b>{chatbots.join(', ') || 'none'}</b>
        </p>
        <p className="text-muted-foreground mt-1 text-[13px]">
          This page shows only the tasks your roles allow, for the chatbots you work in. If you need a page
          you cannot see, ask a System Administrator to check your roles.
        </p>
      </CardContent>
    </Card>
  );
}

/** Help: the lessons for what this account can do, by chatbot, each with its own link (#id). */
export function HelpPage() {
  const me = useCurrentUser();
  const hash = useLocation().hash;
  const mine = (l: Lesson) => l.needs.length === 0 || l.needs.some((c) => me.capabilities[c]);
  const sections = [{ id: 'general', title: 'General', groups: STAGES }, ...useBotHelp()]
    .map((s) => ({
      ...s,
      groups: s.groups
        .map((g) => ({ ...g, lessons: g.lessons.filter(mine) }))
        .filter((g) => g.lessons.length),
    }))
    .filter((s) => s.groups.length);
  const count = sections.reduce((n, s) => n + s.groups.reduce((m, g) => m + g.lessons.length, 0), 0);

  // Opened from a page's "?": go straight to its lesson.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [hash, count]);

  return (
    <>
      <PageHeader title="Help" />
      <div className="mx-auto grid max-w-[980px] gap-5 p-5 min-[900px]:grid-cols-[220px_1fr]">
        <nav aria-label="Help topics" className="self-start min-[900px]:sticky min-[900px]:top-5">
          <ol className="grid gap-4 text-[13px]">
            <li>
              <a href="#your-access" className="text-primary font-semibold hover:underline">
                Your access
              </a>
            </li>
            {sections.map((s) => (
              <li key={s.id}>
                <b className="block text-[13.5px]">{s.title}</b>
                {s.groups.map((g) => (
                  <div key={g.id} className="mt-1">
                    {s.groups.length > 1 && <span className="text-muted-foreground block">{g.title}</span>}
                    <ul className="grid">
                      {g.lessons.map((l) => (
                        <li key={l.id}>
                          <a href={`#${l.id}`} className="text-primary inline-block py-1 hover:underline">
                            {l.title}
                          </a>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </li>
            ))}
          </ol>
        </nav>
        <div className="grid gap-5">
          <YourAccess />
          {sections.map((s) => (
            <section key={s.id} aria-labelledby={`section-${s.id}`} className="grid gap-3">
              <h2 id={`section-${s.id}`} className="text-[16px] font-semibold">
                {s.title}
              </h2>
              {s.groups.map((g) => (
                <Card key={g.id} className="gap-3">
                  {s.groups.length > 1 && (
                    <CardHeader>
                      <CardTitle className="text-[15px]">{g.title}</CardTitle>
                      {g.summary && <CardDescription className="text-[13px]">{g.summary}</CardDescription>}
                    </CardHeader>
                  )}
                  <CardContent className="grid gap-4 text-[13.5px]">
                    {g.lessons.map((l) => (
                      <section key={l.id} id={l.id} className="scroll-mt-20 border-b pb-4 last:border-b-0">
                        <h3 className="text-[14px] font-semibold">{l.title}</h3>
                        {l.results && (
                          <ul className="mt-2 grid gap-3">
                            {l.results.map((result) => (
                              <li key={result.id}>
                                <span
                                  className={cn('inline-block rounded px-2 py-0.5', LOOK[result.colour].tag)}
                                >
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
                        {l.tip && (
                          <p className="bg-muted/50 mt-2 rounded-md px-3 py-2 text-[13px]">{l.tip}</p>
                        )}
                        {l.video && <LessonVideo lesson={l} />}
                      </section>
                    ))}
                  </CardContent>
                </Card>
              ))}
            </section>
          ))}
        </div>
      </div>
    </>
  );
}
