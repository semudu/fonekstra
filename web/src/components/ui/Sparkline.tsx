import { useId } from "react";

interface SparklineProps {
  values?: number[];
  width?: number;
  height?: number;
  className?: string;
}

export function Sparkline({ values, width = 88, height = 26, className }: SparklineProps) {
  const gradId = useId();

  if (!values || values.length < 2) {
    const midY = (height / 2).toFixed(1);
    return (
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className={className}
        aria-hidden="true"
      >
        <line
          x1={2}
          y1={midY}
          x2={width - 2}
          y2={midY}
          stroke="var(--border-strong)"
          strokeWidth={1.2}
          strokeDasharray="3 3"
        />
      </svg>
    );
  }

  let min = values[0];
  let max = values[0];
  for (let i = 1; i < values.length; i++) {
    if (values[i] < min) min = values[i];
    if (values[i] > max) max = values[i];
  }
  const span = max - min || 1;
  const padX = 3;
  const padY = 3.5;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const coords = values.map((v, i) => {
    const x = padX + (i / (values.length - 1)) * innerW;
    const y = padY + (1 - (v - min) / span) * innerH;
    return [x, y] as const;
  });

  const linePoints = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const areaPoints = `${coords[0][0].toFixed(1)},${height - 1} ${linePoints} ${coords[coords.length - 1][0].toFixed(1)},${height - 1}`;
  const [lastX, lastY] = coords[coords.length - 1];

  const first = values[0];
  const last = values[values.length - 1];
  const color =
    last > first ? "var(--positive)" : last < first ? "var(--negative)" : "var(--fg-subtle)";

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity={0.26} />
          <stop offset="100%" stopColor={color} stopOpacity={0.0} />
        </linearGradient>
      </defs>
      <polygon points={areaPoints} fill={`url(#${gradId})`} />
      <polyline
        points={linePoints}
        fill="none"
        stroke={color}
        strokeWidth={1.75}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx={lastX} cy={lastY} r={2.2} fill={color} />
    </svg>
  );
}
