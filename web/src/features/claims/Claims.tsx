import type { Claim } from "../../shared/types";
import styles from "./Claims.module.css";

function v(x: number | null): string {
  if (x == null) return "–";
  return Math.abs(x) >= 100 ? x.toFixed(0) : Number(x.toPrecision(3)).toString();
}

export function Claims({ claims }: { claims: Claim[] }) {
  const held = claims.filter((c) => c.passed).length;
  return (
    <div className={styles.wrap}>
      <p className={styles.score}><b className="num">{held} of {claims.length}</b> claims held.</p>
      <ul className={styles.list}>
        {claims.map((c) => (
          <li key={c.id} data-passed={c.passed}>
            <span className={styles.icon} aria-label={c.passed ? "held" : "failed"}>{c.passed ? "✓" : "✗"}</span>
            <span className={styles.text}>{c.claim}</span>
            <span className={`${styles.val} num`}>{v(c.value)} <small>vs {v(c.against)}</small></span>
          </li>
        ))}
      </ul>
    </div>
  );
}
