import { useId } from "react";

interface FonekstraLogoProps {
  size?: number;
  className?: string;
}

/** Official Fonekstra Concept C mark: frosted alabaster tile, folded teal/mint F, indigo AI spark. */
export function FonekstraLogo({ size = 36, className }: FonekstraLogoProps) {
  const uid = useId().replace(/:/g, "");
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <defs>
        <linearGradient id={`${uid}-tile`} x1="12" y1="8" x2="88" y2="92" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="100%" stopColor="#edf2f7" />
        </linearGradient>
        <linearGradient id={`${uid}-stem`} x1="34" y1="40" x2="54" y2="76" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0f766e" />
          <stop offset="100%" stopColor="#0a5550" />
        </linearGradient>
        <linearGradient id={`${uid}-top`} x1="34" y1="44" x2="64" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0f766e" />
          <stop offset="48%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#0d9488" />
        </linearGradient>
        <linearGradient id={`${uid}-mid`} x1="31" y1="63" x2="65" y2="45" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#10b981" />
          <stop offset="55%" stopColor="#14b8a6" />
          <stop offset="100%" stopColor="#0f766e" />
        </linearGradient>
        <linearGradient id={`${uid}-spark`} x1="65" y1="22" x2="81" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#818cf8" />
          <stop offset="100%" stopColor="#4f46e5" />
        </linearGradient>
      </defs>

      <rect
        x="4"
        y="4"
        width="92"
        height="92"
        rx="24"
        fill={`url(#${uid}-tile)`}
        stroke="#d9e2ec"
        strokeWidth="2.4"
      />
      <line
        x1="36"
        y1="43"
        x2="60"
        y2="30"
        stroke={`url(#${uid}-top)`}
        strokeWidth="11.5"
        strokeLinecap="round"
      />
      <line
        x1="36"
        y1="43"
        x2="50"
        y2="73"
        stroke={`url(#${uid}-stem)`}
        strokeWidth="11.5"
        strokeLinecap="round"
      />
      <line
        x1="33"
        y1="63"
        x2="62"
        y2="48"
        stroke={`url(#${uid}-mid)`}
        strokeWidth="11"
        strokeLinecap="round"
      />
      <path d="M40.5 52.8 L51.5 47.2 L47.2 58.6 L39.2 62.6 Z" fill="#34d399" opacity="0.45" />
      <path
        d="M74 20.5 C74.6 25.8 76.2 27.4 81.5 28 C76.2 28.6 74.6 30.2 74 35.5 C73.4 30.2 71.8 28.6 66.5 28 C71.8 27.4 73.4 25.8 74 20.5 Z"
        fill={`url(#${uid}-spark)`}
      />
    </svg>
  );
}
