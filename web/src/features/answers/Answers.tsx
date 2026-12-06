import type { Design, Split } from "../../shared/types";
import { DESIGNS, SHORT } from "../../shared/types";
import { Mark } from "../../shared/Mark";
import { pct } from "../../shared/format";
import styles from "./Answers.module.css";

export function Answers({ s, kinds }: { s: Split; kinds: Record<string, string> }) {
  return (
    <table className={styles.table}>
      <caption className="sr">Share of questions answered right, by kind of question and design</caption>
      <thead>
        <tr><th scope="col">Question</th>{DESIGNS.map((d) => <th key={d} scope="col"><span className={styles.h}><Mark design={d as Design} />{SHORT[d as Design]}</span></th>)}</tr>
      </thead>
      <tbody>
        {Object.entries(kinds).map(([k, label]) => (
          <tr key={k}>
            <th scope="row">{label}</th>
            {DESIGNS.map((d) => {
              const v = s.designs[d][`answer_${k}`]?.mean ?? null;
              return (
                <td key={d}>
                  <span className={styles.cell}>
                    <span className={styles.track}><span className={styles.fill} data-design={d} style={{ width: `${(v ?? 0) * 100}%` }} /></span>
                    <span className="num">{pct(v)}</span>
                  </span>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
