import type { components } from '@/api/schema';

export type Programme = components['schemas']['StaffMember']['programmes'][number];

/** Every programme the server knows (src/shalamar/programmes.py), in its order. */
export const PROGRAMMES: readonly Programme[] = ['paediatrics'];

export const PROGRAMME_NAME: Partial<Record<Programme, string>> = {
  paediatrics: "Child's illness",
};

/** "Child's illness": the programmes a staff member works in, in words. */
export const programmeNames = (v: readonly Programme[]) =>
  v.map((p) => PROGRAMME_NAME[p] ?? p).join(', ') || 'None';
