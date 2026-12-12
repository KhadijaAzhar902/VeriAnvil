/** VeriAnvil mark: an anvil with a check struck into its face. Same geometry as app/icon.svg. */
export default function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className="shrink-0">
      <rect width="32" height="32" rx="7" fill="var(--accent)" />
      <path fill="var(--accent-fg)" d="M6 9h21v4c-3 .3-5.5 1.6-6.5 4v2.5l3 2.5v2H10v-2l3-2.5V17c-3.8-.4-6.5-3-7-8z" />
      <path fill="none" stroke="var(--accent)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" d="M13.5 12.7l2 2 3.8-3.9" />
    </svg>
  );
}
