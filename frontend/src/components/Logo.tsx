/** The speech-bubble-and-cross mark. `inverse`: white tile, for the green bar and sign-in panel. */
export function Logo({ size = 34, inverse = true }: { size?: number; inverse?: boolean }) {
  const tile = inverse ? '#fff' : '#0B6E4F';
  const mark = inverse ? '#0B6E4F' : '#fff';
  return (
    <svg width={size} height={size} viewBox="0 0 34 34" aria-hidden="true" className="flex-none">
      <rect width="34" height="34" rx="9" fill={tile} />
      <path
        d="M9 11.5A3.5 3.5 0 0 1 12.5 8h9A3.5 3.5 0 0 1 25 11.5v6a3.5 3.5 0 0 1-3.5 3.5H15l-4.2 3.6c-.6.5-1.3.1-1.3-.6V21A3.5 3.5 0 0 1 9 17.5z"
        fill={mark}
      />
      <path d="M17 11.2v6.6M13.7 14.5h6.6" stroke={tile} strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}
