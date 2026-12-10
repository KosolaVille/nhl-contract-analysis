/** The site's mark: a puck seen from above with a rising value line, on an ice tile. */
export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id="bm-ice" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#d9f2ff" />
          <stop offset="1" stopColor="#4f8ff0" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="8" fill="url(#bm-ice)" />
      <rect x="1.5" y="1.5" width="29" height="29" rx="7.5" fill="none" stroke="#fff" strokeOpacity="0.55" />
      <ellipse cx="16" cy="21.5" rx="9" ry="3.4" fill="#07111f" />
      <ellipse cx="16" cy="19.6" rx="9" ry="3.4" fill="#16263d" />
      <path d="M7.5 14.5 12.5 10.5 16.5 12.5 24.5 6.5" fill="none" stroke="#07111f" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="24.5" cy="6.5" r="1.8" fill="#07111f" />
    </svg>
  );
}
