import { AppLink } from '@/components/layout/AppLink';
import { Button } from '@/components/ui/button';

type Props = {
  title: string;
  detail?: string;
  action?: { label: string; onClick: () => void };
  link?: { label: string; href: string };
};

/** A whole-page message: loading, not allowed, or the server not answering. */
export function FullPageMessage({ title, detail, action, link }: Props) {
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-lg font-semibold">{title}</h1>
      {detail && <p className="text-muted-foreground mt-2">{detail}</p>}
      <div className="mt-6 flex gap-3">
        {action && <Button onClick={action.onClick}>{action.label}</Button>}
        {link && (
          <Button asChild variant="outline">
            <AppLink href={link.href}>{link.label}</AppLink>
          </Button>
        )}
      </div>
    </main>
  );
}
