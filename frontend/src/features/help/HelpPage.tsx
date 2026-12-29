import { useQueries, useQuery } from '@tanstack/react-query';
import { PlayIcon } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { programmesOf, useProgrammes } from '@/features/staff/programmes';
import { useCurrentUser } from '@/features/auth/current-user';
import { ownPages } from '@/features/parts/own';

import { STAGES, type Lesson } from './content';

/** A part of the page: General, then one per chatbot. */
type Section = { id: string; title: string; lessons: Lesson[] };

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
  return mine.map((p, i) => ({ id: p.id, title: p.name, lessons: loaded[i]?.data ?? [] }));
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

/** Help: the tasks this account can do, by chatbot; each opens to its steps and video. */
export function HelpPage() {
  const me = useCurrentUser();
  const hash = useLocation().hash.slice(1);
  const mine = (l: Lesson) => l.needs.some((c) => me.capabilities[c]);
  const general = { id: 'general', title: 'General', lessons: STAGES.flatMap((s) => s.lessons) };
  const sections = [general, ...useBotHelp()]
    .map((s) => ({ ...s, lessons: s.lessons.filter(mine) }))
    .filter((s) => s.lessons.length);
  const count = sections.reduce((n, s) => n + s.lessons.length, 0);

  // Opened from a page's "?": go straight to its lesson.
  useEffect(() => {
    if (hash) document.getElementById(hash)?.scrollIntoView({ block: 'start' });
  }, [hash, count]);

  return (
    <>
      <PageHeader title="Help" />
      <div className="mx-auto grid max-w-[720px] gap-4 p-5">
        {!sections.length && (
          <p className="text-muted-foreground text-[13.5px]">There are no guides for your roles.</p>
        )}
        {sections.map((s) => (
          <section key={s.id} aria-labelledby={`section-${s.id}`}>
            <h2
              id={`section-${s.id}`}
              className="text-muted-foreground mb-1 text-[12px] font-semibold uppercase"
            >
              {s.title}
            </h2>
            <Card className="gap-0 divide-y py-0">
              {s.lessons.map((l) => (
                <details key={l.id} id={l.id} open={l.id === hash || undefined} className="scroll-mt-20 px-4">
                  <summary className="cursor-pointer py-2.5 text-[13.5px] font-medium">{l.title}</summary>
                  <div className="pb-3 text-[13px]">
                    <ol className="grid list-decimal gap-1 pl-5">
                      {l.steps.map((step) => (
                        <li key={step}>{step}</li>
                      ))}
                    </ol>
                    {l.video && <LessonVideo lesson={l} />}
                  </div>
                </details>
              ))}
            </Card>
          </section>
        ))}
      </div>
    </>
  );
}
