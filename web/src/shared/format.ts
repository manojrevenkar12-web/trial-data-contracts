const minus = "−";

export function num(v: number | null | undefined, d = 0): string {
  if (v == null) return "–";
  const s = Math.abs(v).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
  return v < 0 ? minus + s : s;
}

export function pct(v: number | null | undefined, d = 0): string {
  return v == null ? "–" : `${num(v * 100, d)}%`;
}

export function eur(v: number | null | undefined): string {
  return v == null ? "–" : `€${num(v, 0)}`;
}

export function days(v: number | null | undefined): string {
  if (v == null) return "–";
  return `${num(v, v < 10 ? 1 : 0)} days`;
}

export function signed(v: number | null | undefined, f: (x: number) => string): string {
  if (v == null) return "–";
  if (Math.abs(v) < 1e-9) return "0";
  return (v > 0 ? "+" : minus) + f(Math.abs(v));
}
