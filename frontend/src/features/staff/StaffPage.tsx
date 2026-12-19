import { PageHeader } from '@/components/layout/PageHeader';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

import { AddStaffForm } from './AddStaffForm';
import { useStaff, useStaffOptions } from './api';
import { StaffTable } from './StaffTable';

/** Staff Accounts (administrators): who can sign in, and what each person can do. */
export function StaffPage() {
  const staff = useStaff();
  const options = useStaffOptions();
  return (
    <>
      <PageHeader title="Staff Accounts" />
      <div className="mx-auto grid max-w-[1360px] gap-5 p-5 min-[900px]:grid-cols-[340px_minmax(0,1fr)]">
        <AddStaffForm catalogue={options.data} />
        <Card className="min-w-0 gap-0">
          <CardHeader className="pb-3">
            <CardTitle className="text-[15px]">Accounts</CardTitle>
          </CardHeader>
          <CardContent className="relative overflow-x-auto">
            {staff.isPending ? (
              <p className="text-muted-foreground text-xs">Loading…</p>
            ) : staff.isError ? (
              <p role="alert" className="text-destructive text-sm">
                {staff.error.message}
              </p>
            ) : (
              <StaffTable staff={staff.data} catalogue={options.data} />
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
