import { Component, type ReactNode } from 'react';

import { isStaleBuild, reloadForUpdate } from '@/app/after-update';
import { Button } from '@/components/ui/button';

type State = { failed: boolean };

/** A crash in what a chatbot draws stays in its own box: the page around it keeps working. */
export class PartBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override componentDidCatch(error: unknown) {
    // A page opened before an update asks for files the new build no longer has.
    if (isStaleBuild(error)) reloadForUpdate();
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="bg-card grid justify-items-start gap-2 rounded-xl border p-3 text-[13px]">
        <span>
          This part could not be shown. The rest of the page still works. If it keeps happening, tell the
          system administrator.
        </span>
        <Button size="sm" variant="outline" onClick={() => this.setState({ failed: false })}>
          Try again
        </Button>
      </div>
    );
  }
}
