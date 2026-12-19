import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { cn } from '@/lib/utils';

import type { StaffCatalogue } from './api';
import { jobTitlesByDepartment } from './options';

// A select item cannot have an empty value; "no job title" is '' everywhere else.
const NONE = '__none__';

type Props = {
  catalogue: StaffCatalogue | undefined;
  value: string;
  onChange: (jobTitle: string) => void;
  id?: string;
  'aria-label'?: string;
  className?: string;
};

export function JobTitleSelect({ catalogue, value, onChange, id, className, ...aria }: Props) {
  return (
    <Select value={value || NONE} onValueChange={(v) => onChange(v === NONE ? '' : v)}>
      <SelectTrigger id={id} className={cn('w-full', className)} aria-label={aria['aria-label']}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={NONE}>No job title</SelectItem>
        {catalogue &&
          jobTitlesByDepartment(catalogue).map((g) => (
            <SelectGroup key={g.department}>
              <SelectLabel>{g.department}</SelectLabel>
              {g.titles.map((j) => (
                <SelectItem key={j.id} value={j.id}>
                  {j.title}
                </SelectItem>
              ))}
            </SelectGroup>
          ))}
      </SelectContent>
    </Select>
  );
}
