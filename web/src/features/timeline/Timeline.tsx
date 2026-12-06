import { motion, useReducedMotion } from "framer-motion";
import type { Design, DetectRow } from "../../shared/types";
import { DESIGNS, SHORT } from "../../shared/types";
import { Mark } from "../../shared/Mark";
import { num } from "../../shared/format";
import styles from "./Timeline.module.css";

const TICKS = [0, 70, 140, 210];

/** Each feed problem as a lane: when it started, and the day each design found it. */
export function Timeline({ rows, days }: { rows: DetectRow[]; days: number }) {
  const reduce = useReducedMotion();
  const x = (d: number) => `${Math.min(100, (d / days) * 100)}%`;
  return (
    <figure className={styles.fig} aria-labelledby="timeline-cap">
      <div className={styles.legend} aria-hidden="true">
        {DESIGNS.map((d) => (
          <span key={d}><Mark design={d} />{SHORT[d]}</span>
        ))}
        <span><i className={styles.bandKey} />problem open</span>
      </div>
      <div className={styles.head} aria-hidden="true">
        <span />
        <div className={styles.axis}>
          {TICKS.map((t) => <span key={t} style={{ left: x(t) }}>week {t / 7}</span>)}
        </div>
        {DESIGNS.map((d) => <span key={d} className={styles.colHead}>{SHORT[d]}</span>)}
      </div>
      <ol className={styles.rows}>
        {rows.map((r, i) => {
          const found = DESIGNS.map((d) => r[d].days).filter((v): v is number => v != null);
          const anyNever = DESIGNS.some((d) => r[d].days == null);
          const end = anyNever ? days : Math.max(r.start + Math.max(0, ...found), r.start + 7);
          return (
            <li key={r.kind + r.where} className={styles.row}>
              <div className={styles.label}>
                <b>{r.label}</b>
                <span>{r.where}, from day {r.start}</span>
              </div>
              <div className={styles.track} role="img"
                   aria-label={`${r.label}: ${DESIGNS.map((d) => `${SHORT[d]} ${say(r[d])}`).join(", ")}`}>
                <span className={styles.band} style={{ left: x(r.start), width: `calc(${x(end - r.start)})` }} />
                <span className={styles.start} style={{ left: x(r.start) }} />
                {DESIGNS.map((d, j) => {
                  const v = r[d].days;
                  const at = v == null ? days : r.start + v;
                  return (
                    <motion.span key={d} className={styles.mark} data-design={d} data-never={v == null || undefined}
                      style={{ top: `${6 + j * 9}px` }}
                      initial={reduce ? { left: x(at) } : { left: x(r.start), opacity: 0 }}
                      animate={{ left: x(at), opacity: 1 }}
                      transition={{ duration: reduce ? 0 : 0.9, delay: reduce ? 0 : 0.15 + i * 0.07, ease: [0.2, 0, 0, 1] }}>
                      <Mark design={d as Design} size={10} />
                    </motion.span>
                  );
                })}
              </div>
              {DESIGNS.map((d) => (
                <span key={d} className={`${styles.cell} num`} data-never={r[d].days == null || undefined}>{say(r[d])}</span>
              ))}
            </li>
          );
        })}
      </ol>
      <figcaption id="timeline-cap" className={styles.cap}>
        Days from the start of each problem to the day each design noticed it, averaged over the samples where it did;
        "missed" counts the samples where it never did. The grey band runs until the last design found it.
      </figcaption>
    </figure>
  );
}

function say(f: { days: number | null; missed: number }): string {
  if (f.days == null) return "not found";
  const d = f.days < 0.5 ? "same day" : `${f.days < 10 ? num(f.days, 1) : num(f.days)} d`;
  return f.missed ? `${d}, missed ${f.missed}×` : d;
}
