/** Dates and times as every staff page shows them: day month year, 24-hour clock ("20 Nov 2026, 17:11"),
 * the same on any browser, whatever its language. */
const LOCALE = 'en-GB';

/** "24 Oct, 09:15", or `empty` when there is none. */
export function when(iso: string | null | undefined, empty = 'Never'): string {
  if (!iso) return empty;
  return new Date(iso).toLocaleString(LOCALE, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** "09:15". */
export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' });
}

/** "1 Feb 2024" from "2024-02-01", without a time-zone shift. */
export function day(isoDate: string | null | undefined): string {
  if (!isoDate) return '';
  const [y, m, d] = isoDate.split('-').map(Number);
  if (!y || !m || !d) return isoDate;
  return new Date(y, m - 1, d).toLocaleDateString(LOCALE, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

/** Today as YYYY-MM-DD in the browser's time zone (the latest date of birth allowed). */
export function today(): string {
  const t = new Date();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
}

/** "Hina Khan" -> "HK". */
export function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w.charAt(0).toUpperCase())
      .join('') || '?'
  );
}

/** "Page · Paediatric Triage", the title every staff page uses. */
export function pageTitle(page: string): string {
  return `${page} · Paediatric Triage`;
}

/** "24 Oct 2025, 09:15": where the year matters (the Audit Log). */
export function whenFull(iso: string): string {
  return new Date(iso).toLocaleString(LOCALE, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
