/** "8 mo" under two years, then "3 yr". */
export function age(months: number | null | undefined): string {
  if (months == null) return '';
  return months < 24 ? `${months} mo` : `${Math.floor(months / 12)} yr`;
}
