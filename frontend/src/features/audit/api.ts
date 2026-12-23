import { keepPreviousData, useQuery } from '@tanstack/react-query';

import { api, ApiError, call, type Schemas } from '@/api/client';

export type AuditEntry = Schemas['AuditEntry'];
export type AuditFilters = {
  start?: string;
  end?: string;
  tab: 'staff' | 'other' | '';
  category: string;
  who: string;
  q: string;
};

/** The filters as the server takes them: empty ones left out. */
function query(f: AuditFilters): Partial<AuditFilters> {
  const out: Partial<AuditFilters> = {};
  if (f.start) out.start = f.start;
  if (f.end) out.end = f.end;
  if (f.tab) out.tab = f.tab;
  if (f.category) out.category = f.category;
  if (f.who) out.who = f.who;
  if (f.q) out.q = f.q;
  return out;
}

export function useAudit(filters: AuditFilters) {
  return useQuery({
    queryKey: ['audit', filters],
    queryFn: () => call(api.GET('/api/v2/audit', { params: { query: query(filters) } })),
    // The old list stays on screen while a new search is asked for.
    placeholderData: keepPreviousData,
  });
}

/** The chain of entries checked from the first: intact, or where it breaks. */
export function useAuditSeal() {
  return useQuery({ queryKey: ['audit', 'verify'], queryFn: () => call(api.GET('/api/v2/audit/verify')) });
}

/** The entries the page shows, as a CSV file (administrators; the server records it). */
export async function downloadCsv(filters: AuditFilters): Promise<void> {
  const res = await api.GET('/api/v2/audit/export.csv', {
    params: { query: query(filters) },
    parseAs: 'blob',
  });
  if (!res.response.ok || !(res.data instanceof Blob)) throw new ApiError(res.response.status, res.error);
  const name =
    /filename="([^"]+)"/.exec(res.response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'audit-log.csv';
  const url = URL.createObjectURL(res.data);
  const link = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** One chatbot's case data, de-identified: one row per case (administrators; recorded). */
export async function downloadCaseDataCsv(programme: string): Promise<void> {
  const res = await api.GET('/api/v2/programmes/{programme}/study.csv', {
    params: { path: { programme } },
    parseAs: 'blob',
  });
  if (!res.response.ok || !(res.data instanceof Blob)) throw new ApiError(res.response.status, res.error);
  const name =
    /filename="([^"]+)"/.exec(res.response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'case-data.csv';
  const url = URL.createObjectURL(res.data);
  const link = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** A date picked on the page, as the moment its day starts (and the day after ends) in UTC. */
export function dayStart(day: string): string | undefined {
  return day ? new Date(`${day}T00:00:00`).toISOString().slice(0, 19) : undefined;
}

export function dayAfter(day: string): string | undefined {
  if (!day) return undefined;
  const d = new Date(`${day}T00:00:00`);
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 19);
}
