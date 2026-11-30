/*
  WHAT THIS FILE DOES:
  Lemur's logo: an atom whose three orbits are ring-tailed lemur tails (white with
  black rings), with a nucleus and one electron. Drawn as an SVG (shapes described
  in code, so it stays sharp at any size). The full app icon, on its orange tile, is
  desktop/icon/lemur-icon.svg.

  Use it like:  <LemurLogo size={28} />            (on the orange tile)
                <LemurLogo size={20} onDark />     (on a black tile: grey rings, orange nucleus)

  Small sizes (24 px and under) draw fewer, wider rings so the stripes don't blur into grey.
*/
export default function LemurLogo({ size = 28, onDark = false, className = "" }) {
  const small = size <= 24;
  const band = onDark ? "#71717A" : "#111111"; // the tail's dark rings
  const light = "#F5F5F4"; // the tail's white rings
  const core = onDark ? "#F97316" : "#111111"; // nucleus and electron
  const width = small ? 62 : 44;
  const ring = small ? 62 : 30;
  const orbit = (rotate, offset) => (
    <g key={rotate} transform={`rotate(${rotate} 512 512)`}>
      <ellipse cx="512" cy="512" rx="330" ry="118" fill="none" stroke={light} strokeWidth={width} />
      <ellipse
        cx="512"
        cy="512"
        rx="330"
        ry="118"
        fill="none"
        stroke={band}
        strokeWidth={width + 1}
        strokeDasharray={`${ring} ${ring}`}
        strokeDashoffset={offset * ring}
      />
    </g>
  );
  return (
    <svg width={size} height={size} viewBox="150 150 724 724" className={className} aria-label="Lemur">
      {orbit(0, 0)}
      {orbit(60, 0.5)}
      {orbit(-60, 1)}
      <g transform="rotate(60 512 512)">
        <circle cx="764.8" cy="587.8" r={small ? 58 : 44} fill={core} stroke={light} strokeWidth="10" />
      </g>
      <circle cx="512" cy="512" r={small ? 84 : 66} fill={core} stroke={light} strokeWidth="12" />
    </svg>
  );
}
