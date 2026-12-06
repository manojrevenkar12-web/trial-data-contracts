import type { Split } from "../../shared/types";
import { num, pct, signed } from "../../shared/format";
import styles from "./Ablations.module.css";

const COLS: { key: string; label: string; f: (v: number) => string }[] = [
  { key: "wrong_alerts", label: "Wrong study alerts", f: (v) => num(v, 1) },
  { key: "false_site_alerts", label: "False site alerts", f: (v) => num(v) },
  { key: "count_error_max_pct", label: "Worst count error", f: (v) => pct(v) },
  { key: "wrong_protocol_days", label: "Days on old protocol", f: (v) => num(v) },
  { key: "defects_undetected", label: "Problems never found", f: (v) => num(v, 1) },
  { key: "identifiers_exposed", label: "Identifiers reaching AI", f: (v) => num(v) },
  { key: "ungrounded_shown", label: "Invented numbers shown", f: (v) => num(v, 1) },
  { key: "rows_scanned", label: "Rows scanned", f: (v) => `${num(v / 1000)}k` },
];

/** Each row turns one platform switch off; cells are the change against the full platform on the same samples. */
export function Ablations({ s, names }: { s: Split; names: Record<string, string> }) {
  const keys = Object.keys(s.designs).filter((k) => k.startsWith("platform_"));
  return (
    <div className={styles.scroll} tabIndex={0} aria-label="Ablation table, scrolls sideways">
      <table className={styles.table}>
        <caption className="sr">Change against the full platform when one switch is off</caption>
        <thead>
          <tr><th scope="col">Switch turned off</th>{COLS.map((c) => <th key={c.key} scope="col">{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {keys.map((k) => (
            <tr key={k}>
              <th scope="row">{names[k].replace(/^Platform /, "")}</th>
              {COLS.map((c) => {
                const v = s.paired[`${k}.${c.key}`]?.mean ?? null;
                const worse = v != null && Math.abs(v) > 1e-9 && v > 0;
                return <td key={c.key} className="num" data-worse={worse || undefined}>{signed(v, c.f)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
