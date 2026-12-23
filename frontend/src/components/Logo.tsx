import { useId, type ComponentProps } from "react";

/** The APEXA mark. The heartbeat line is cut out of the heart, so the mark works on any background. */
export function LogoMark(props: ComponentProps<"svg">) {
  const id = useId();
  return (
    <svg viewBox="340 72 520 564" aria-hidden="true" focusable="false" {...props}>
      <defs>
        <linearGradient id={`${id}l`} gradientUnits="userSpaceOnUse" x1="385" y1="275" x2="600" y2="570">
          <stop stopColor="#138b87" />
          <stop offset="1" stopColor="#0c5d60" />
        </linearGradient>
        <linearGradient id={`${id}r`} gradientUnits="userSpaceOnUse" x1="800" y1="275" x2="620" y2="580">
          <stop stopColor="#55c4bc" />
          <stop offset="1" stopColor="#2fa39b" />
        </linearGradient>
        <mask id={`${id}p`} maskUnits="userSpaceOnUse" x="340" y="72" width="520" height="564">
          <rect x="340" y="72" width="520" height="564" fill="#fff" />
          <path d="M390 400H470L492 350L518 455L540 400H810" fill="none" stroke="#000" strokeWidth="16" strokeLinecap="round" strokeLinejoin="round" />
        </mask>
      </defs>
      <circle cx="452" cy="150" r="62" fill="#0f7b78" />
      <circle cx="748" cy="150" r="62" fill="#40b8b1" />
      <g mask={`url(#${id}p)`}>
        <path d="M588 300C562.8 270.9 533.1 251 473.5 251C424.8 251 363.4 286 363.4 371.3C363.4 415.5 391.4 469.4 430.6 505C469.1 541.1 531 578 588 620Z" fill={`url(#${id}l)`} />
        <path d="M612 300C637.2 270.9 666.9 251 726.5 251C775.2 251 836.6 286 836.6 371.3C836.6 415.5 808.6 469.4 769.4 505C730.9 541.1 669 578 612 620Z" fill={`url(#${id}r)`} />
      </g>
    </svg>
  );
}

/** The full logo: mark, name and tagline. */
export function Logo() {
  return (
    <div className="logo">
      <LogoMark className="logo-mark" />
      <div>
        <p className="logo-name">APEXA</p>
        <p className="logo-tag">AI clinical reasoning trainer</p>
      </div>
    </div>
  );
}
