import type { NumberProgramme } from './api';
import type { IssuedCodes } from './codes';

/** Runs a save, asking first when the person may already be registered (useDuplicateCheck). */
export type Checked = <T>(run: (confirmDuplicate: boolean) => Promise<T>) => Promise<T>;

/** What a chatbot's own part of a number's page is given (features/parts/pages.ts). */
export type SectionProps = {
  phone: string;
  section: NumberProgramme;
  onCodes: (codes: IssuedCodes) => void;
  checked: Checked;
};
