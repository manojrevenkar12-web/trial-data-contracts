import type { Design } from "./types";

/** The shape that goes with each design's colour, so identity never rests on colour alone. */
export function Mark({ design, size = 12 }: { design: Design; size?: number }) {
  const c = `var(--${design === "platform" ? "platform" : design === "nightly_etl" ? "today" : "model"})`;
  const h = size / 2;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" style={{ flex: "none" }}>
      {design === "platform" && <circle cx={h} cy={h} r={h - 1} fill={c} />}
      {design === "nightly_etl" && <path d={`M${h} 1 L${size - 1} ${size - 1} L1 ${size - 1} Z`} fill={c} />}
      {design === "llm_alone" && <rect x={1.5} y={1.5} width={size - 3} height={size - 3} fill={c} />}
    </svg>
  );
}
