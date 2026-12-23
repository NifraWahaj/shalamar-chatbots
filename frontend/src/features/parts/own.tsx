import { lazy, Suspense, type ComponentType } from 'react';

import { PartBoundary } from './PartBoundary';
import type { BotPages } from './pages';

const FOLDER = /\/bots\/([a-z][a-z0-9_]*)\/index\.tsx?$/;
type Folders = Record<string, () => Promise<{ default: BotPages }>>;

/** Each chatbot's folder, by its programme; its code is fetched when first shown. */
const folders = new Map(
  Object.entries(import.meta.glob<{ default: BotPages }>('/src/bots/*/index.{ts,tsx}') as Folders).map(
    ([file, load]) => [FOLDER.exec(file)?.[1] ?? '', load],
  ),
);

/** What a chatbot adds, or nothing for one with no folder. */
export const ownPages = async (programme: string): Promise<BotPages> =>
  (await folders.get(programme)?.())?.default ?? {};

/**
 * One of a chatbot's own components, or `Shared` for a chatbot that has none. It loads and fails on
 * its own: what goes wrong in it is shown in its place, and the rest of the page carries on.
 */
export function ownOr<P extends object>(
  pick: (pages: BotPages) => ComponentType<P> | undefined,
  Shared: ComponentType<P>,
  from: Map<string, () => Promise<{ default: BotPages }>> = folders,
): ComponentType<P & { programme: string }> {
  const found = new Map<string, ComponentType<P>>();
  return function Own({ programme, ...rest }) {
    const load = from.get(programme);
    if (load && !found.has(programme)) {
      found.set(
        programme,
        lazy(async () => {
          try {
            return { default: pick((await load()).default) ?? Shared };
          } catch (error) {
            found.delete(programme); // asked for again when it is next shown
            throw error;
          }
        }) as ComponentType<P>,
      );
    }
    const Shown = found.get(programme) ?? Shared;
    return (
      <PartBoundary key={programme}>
        <Suspense fallback={<p className="text-muted-foreground text-[13px]">Loading…</p>}>
          <Shown {...(rest as unknown as P)} />
        </Suspense>
      </PartBoundary>
    );
  };
}
