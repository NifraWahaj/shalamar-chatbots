import { createContext, use, type ReactNode } from 'react';

export type ConfirmOptions = {
  title: string;
  description?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Red confirm button: for something that cannot easily be undone. */
  destructive?: boolean;
};

export type Confirm = (options: ConfirmOptions) => Promise<boolean>;

export const ConfirmContext = createContext<Confirm | null>(null);

/**
 * Ask before acting: `if (!(await confirm({ title: '…' }))) return;`. One mis-click must not
 * change what someone can do or what a family receives.
 */
export function useConfirm(): Confirm {
  const confirm = use(ConfirmContext);
  if (!confirm) throw new Error('useConfirm is only available inside <ConfirmProvider>');
  return confirm;
}
