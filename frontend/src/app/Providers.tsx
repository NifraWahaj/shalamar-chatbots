import { QueryClientProvider, type QueryClient } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { ConfirmProvider } from '@/components/ConfirmProvider';
import { Toaster } from '@/components/ui/sonner';

export function Providers({ client, children }: { client: QueryClient; children: ReactNode }) {
  return (
    <QueryClientProvider client={client}>
      <ConfirmProvider>
        {children}
        <Toaster position="bottom-right" closeButton />
      </ConfirmProvider>
    </QueryClientProvider>
  );
}
