import { ChevronDownIcon, DownloadIcon } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useCurrentUser } from '@/features/auth/current-user';
import { programmesOf, useProgrammes } from '@/features/staff/programmes';

import { downloadStudy } from './api';

/** The de-identified case data of each chatbot this account works in that has a study. */
export function StudyDownload() {
  const me = useCurrentUser();
  const all = useProgrammes();
  const studies = programmesOf(me, all).filter((p) => p.study);
  if (!me.capabilities.export_study || !studies.length) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="outline" className="h-7 text-xs">
          <DownloadIcon /> Study data <ChevronDownIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {studies.map((p) => (
          <DropdownMenuItem
            key={p.id}
            onSelect={() => downloadStudy(p.id).catch((e: unknown) => toast.error((e as Error).message))}
          >
            {p.name}: case data, de-identified (CSV)
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
