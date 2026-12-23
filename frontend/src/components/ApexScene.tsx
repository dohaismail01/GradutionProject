import { LogoMark } from "./Logo";

/**
 * The meaning of the name, in one picture: the line leaves the heart and climbs to the summit.
 * "Apex" marks the tip of the heart and the top of the mountain.
 * The shapes run far past the 1000 x 1000 box, so the picture fills a panel of any shape without cropping the middle.
 */
export function ApexScene() {
  return (
    <div className="apex-scene">
      <svg viewBox="0 0 1000 1000" role="img" aria-label="The heartbeat line of the APEXA logo leaves the heart and climbs to the top of a mountain. The tip of the heart and the summit are both marked Apex.">
        <defs>
          <linearGradient id="apex-light" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#55c4bc" />
            <stop offset="1" stopColor="#2fa39b" />
          </linearGradient>
          <linearGradient id="apex-dark" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#138b87" />
            <stop offset="1" stopColor="#0c5d60" />
          </linearGradient>
        </defs>

        <path className="apex-far" d="M-2000 940L-500 800L-250 860L-60 800L110 870L420 800L900 440L1060 600L1210 480L1420 660L3000 1000V3000H-2000Z" />
        <path fill="url(#apex-light)" d="M770 204L625 470L590 430L520 529L455 690L390 812L180 880L-2000 1010V3000H770Z" />
        <path fill="url(#apex-dark)" d="M770 204L872 372L910 340L1040 560L1130 520L3000 1200V3000H770Z" />

        <LogoMark x="80" y="273" width="405.6" height="439.9" />

        <path className="apex-line" pathLength="1" d="M462 529H520L590 430L625 470L770 204" />
        <circle className="apex-summit" cx="770" cy="204" r="15" />
        <text className="apex-word" x="283" y="764">Apex</text>
        <text className="apex-word apex-word-summit" x="770" y="160">Apex</text>
      </svg>
    </div>
  );
}
