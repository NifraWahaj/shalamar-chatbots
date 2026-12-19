import type { StaffCatalogue } from './api';

/** Job titles grouped by department, most senior first. */
export function jobTitlesByDepartment(catalogue: StaffCatalogue) {
  const out = new Map<string, StaffCatalogue['job_titles']>();
  for (const j of catalogue.job_titles) out.set(j.department, [...(out.get(j.department) ?? []), j]);
  return [...out].map(([department, titles]) => ({
    department,
    titles: titles.sort((a, b) => a.rank - b.rank),
  }));
}

export function jobTitleName(catalogue: StaffCatalogue | undefined, id: string): string {
  return catalogue?.job_titles.find((j) => j.id === id)?.title ?? 'No job title';
}

export function roleTitles(catalogue: StaffCatalogue | undefined, ids: string[]): string {
  return ids.map((id) => catalogue?.roles.find((r) => r.id === id)?.title ?? id).join(', ') || 'No role';
}
