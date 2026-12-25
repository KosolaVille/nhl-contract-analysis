/** The site's mark: a puck and a coin in balance on a red faceoff triangle. The same drawing is in public/favicon.svg. */
export function BrandMark({ size = 36 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="2 6 60 56" aria-hidden="true">
      <rect x="4" y="33" width="56" height="6" rx="3" fill="#dff1ff" />
      <path d="M32 39 43 58H21Z" fill="#ff4d5e" />
      <rect x="5" y="18" width="24" height="13" rx="5" fill="#dff1ff" />
      <circle cx="48" cy="21" r="10" fill="none" stroke="#dff1ff" strokeWidth="5" />
    </svg>
  );
}
