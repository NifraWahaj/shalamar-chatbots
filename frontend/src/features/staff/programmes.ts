export type Programme = 'paediatrics' | 'diabetes';
export const PROGRAMME_NAME: Record<Programme, string> = {
  paediatrics: "Child's illness",
  diabetes: 'Diabetes',
};

/** "Child's illness, Diabetes": the programmes a staff member works in, in words. */
export const programmeNames = (v: readonly Programme[]) =>
  v.map((p) => PROGRAMME_NAME[p]).join(', ') || 'None';
