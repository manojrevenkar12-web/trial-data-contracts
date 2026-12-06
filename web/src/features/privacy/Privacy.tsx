import type { Design, Split } from "../../shared/types";
import { DESIGNS, SHORT } from "../../shared/types";
import { Mark } from "../../shared/Mark";
import { num } from "../../shared/format";
import styles from "./Privacy.module.css";

/** What reaches anything an agent or a model reads: full birth dates and identifiers typed into comments. */
export function Privacy({ s }: { s: Split }) {
  return (
    <div className={styles.grid}>
      {DESIGNS.map((d) => {
        const x = s.designs[d];
        return (
          <div key={d} className={styles.tile} data-zero={(x.identifiers_exposed.mean ?? 0) < 0.5 || undefined}>
            <span className={styles.who}><Mark design={d as Design} />{SHORT[d as Design]}</span>
            <span className={`${styles.big} num`}>{num(x.identifiers_exposed.mean)}</span>
            <span className={styles.what}>participant records with an identifier in the AI layer</span>
            <dl className={styles.split}>
              <div><dt>Full birth dates</dt><dd className="num">{num(x.dob_exposed.mean)}</dd></div>
              <div><dt>Names or dates in comments</dt><dd className="num">{num(x.free_text_exposed.mean)}</dd></div>
            </dl>
          </div>
        );
      })}
    </div>
  );
}
