import { usePageTitle } from '@/lib/use-page-title';

/** The page's name: in the browser tab and for screen readers, nothing on screen. */
export function PageHeader({ title }: { title: string }) {
  usePageTitle(title);
  return <h1 className="sr-only">{title}</h1>;
}
