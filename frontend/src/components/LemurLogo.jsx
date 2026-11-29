/*
  WHAT THIS FILE DOES:
  Lemur's logo: a ring-tailed lemur's face, drawn as an SVG (shapes described in
  code, so it stays sharp at any size). Black ears and eye patches, orange eyes,
  black nose. The full app icon (with the striped tail) is desktop/icon/lemur-icon.svg.

  Use it like:  <LemurLogo size={28} />
*/
export default function LemurLogo({ size = 28, className = "" }) {
  return (
    <svg width={size} height={size} viewBox="6 3 52 57" className={className} aria-label="Lemur">
      {/* ears */}
      <path d="M13 24 L8 5 L27 15 Z" fill="#111111" />
      <path d="M51 24 L56 5 L37 15 Z" fill="#111111" />
      <path d="M14.5 20 L11.5 10 L23 16 Z" fill="#6B6B6B" />
      <path d="M49.5 20 L52.5 10 L41 16 Z" fill="#6B6B6B" />
      {/* face */}
      <path
        d="M10 25 C10 11, 54 11, 54 25 C54 38, 42 48, 32 58 C22 48, 10 38, 10 25 Z"
        fill="#FAFAF9"
        stroke="#111111"
        strokeWidth="2"
      />
      {/* grey forehead */}
      <path d="M22 15 C27 13, 37 13, 42 15 C39 21, 35 23, 32 28 C29 23, 25 21, 22 15 Z" fill="#9CA3AF" />
      {/* black eye patches */}
      <path d="M14 26 C15 21, 25 21, 28 27 C30 33, 29 40, 27 44 C22 42, 13 34, 14 26 Z" fill="#111111" />
      <path d="M50 26 C49 21, 39 21, 36 27 C34 33, 35 40, 37 44 C42 42, 51 34, 50 26 Z" fill="#111111" />
      {/* orange eyes with black pupils */}
      <circle cx="22" cy="29" r="4.6" fill="#F97316" />
      <circle cx="42" cy="29" r="4.6" fill="#F97316" />
      <circle cx="22" cy="29.4" r="2" fill="#111111" />
      <circle cx="42" cy="29.4" r="2" fill="#111111" />
      <circle cx="23.3" cy="27.7" r="0.9" fill="#FFFFFF" />
      <circle cx="43.3" cy="27.7" r="0.9" fill="#FFFFFF" />
      {/* black snout */}
      <path d="M27 46 C29 44, 35 44, 37 46 L32 57.5 Z" fill="#111111" />
    </svg>
  );
}
