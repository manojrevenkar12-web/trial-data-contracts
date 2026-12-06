import { useState } from "react";
import { motion } from "framer-motion";
import type { Design, Split } from "../../shared/types";
import { DESIGNS } from "../../shared/types";
import { Mark } from "../../shared/Mark";
import { eur, num, pct } from "../../shared/format";
import styles from "./Designs.module.css";

type Metric = { key: string; label: string; fmt: (v: number | null) => string; better: "low" | "high"; note: string };
const METRICS: Metric[] = [
  { key: "wrong_alerts", label: "Wrong study alerts", fmt: (v) => num(v, 1), better: "low", note: "Study-weeks where the at-risk call differs from the call on the true data." },
  { key: "false_site_alerts", label: "False site alerts", fmt: (v) => num(v), better: "low", note: "Sites reported as stalled that were still randomising." },
  { key: "count_error_max_pct", label: "Worst count error", fmt: (v) => pct(v), better: "low", note: "The worst week's error in a study's randomised count." },
  { key: "wrong_protocol_days", label: "Days on an old protocol", fmt: (v) => num(v), better: "low", note: "Study-days on which alerts used a superseded target." },
  { key: "answer_accuracy", label: "Questions answered right", fmt: (v) => pct(v), better: "high", note: "Enrolment and protocol questions, checked against the truth." },
  { key: "analyst_hours", label: "Analyst hours", fmt: (v) => num(v), better: "low", note: "Reconciliation, investigating false alerts, triage and answering questions (modelled)." },
  { key: "cost_eur", label: "Cost (modelled)", fmt: (v) => eur(v), better: "low", note: "Analyst time, model tokens and warehouse compute for thirty weeks." },
];

export function Designs({ s, names, what }: { s: Split; names: Record<string, string>; what: Record<string, string> }) {
  const [k, setK] = useState(0);
  const m = METRICS[k];
  const vals = DESIGNS.map((d) => ({ d, v: s.designs[d][m.key]?.mean ?? null }));
  const max = Math.max(...vals.map((x) => x.v ?? 0), 1e-9);
  const order = [...vals].sort((a, b) => (m.better === "low" ? (a.v ?? 0) - (b.v ?? 0) : (b.v ?? 0) - (a.v ?? 0)));
  return (
    <div className={styles.wrap}>
      <div role="tablist" aria-label="Measure" className={styles.tabs}>
        {METRICS.map((x, i) => (
          <button key={x.key} role="tab" aria-selected={i === k} className={i === k ? styles.on : undefined} onClick={() => setK(i)}>{x.label}</button>
        ))}
      </div>
      <p className={styles.note}>{m.note} {m.better === "low" ? "Lower is better." : "Higher is better."}</p>
      <ol className={styles.bars} role="tabpanel">
        {order.map(({ d, v }) => (
          <motion.li layout key={d} className={styles.bar} transition={{ duration: 0.3, ease: [0.2, 0, 0, 1] }}>
            <div className={styles.name}><Mark design={d as Design} /><span><b>{names[d]}</b><small>{what[d]}</small></span></div>
            <div className={styles.track}>
              <motion.span className={styles.fill} data-design={d} initial={false} animate={{ width: `${((v ?? 0) / max) * 100}%` }} transition={{ duration: 0.4, ease: [0.2, 0, 0, 1] }} />
            </div>
            <span className={`${styles.value} num`}>{m.fmt(v)}</span>
          </motion.li>
        ))}
      </ol>
    </div>
  );
}
