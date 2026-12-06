import { useState } from "react";
import type { Report } from "../shared/types";
import { useJSON } from "../shared/useJSON";
import { EmptyState, ErrorState, Skeleton } from "../shared/states";
import { days, num, pct } from "../shared/format";
import { Timeline } from "../features/timeline/Timeline";
import { Designs } from "../features/designs/Designs";
import { Privacy } from "../features/privacy/Privacy";
import { Ablations } from "../features/ablations/Ablations";
import { Answers } from "../features/answers/Answers";
import { Claims } from "../features/claims/Claims";
import styles from "./App.module.css";

const WEEKS = 30;

export function App({ url = "./data/report.json" }: { url?: string }) {
  const [state, retry] = useJSON<Report>(url, (d) => !d.dev);
  return (
    <div className={styles.page}>
      <header className={styles.top}>
        <span className={styles.brand}>trial-data-contracts</span>
        <nav aria-label="Sections">
          <a href="#problems">Feed problems</a><a href="#agent">What the agent said</a>
          <a href="#privacy">What AI can read</a><a href="#ablations">What each part buys</a><a href="#claims">Claims</a>
        </nav>
      </header>
      <main>
        {state.status === "loading" && <Skeleton label="Loading the report" />}
        {state.status === "error" && <ErrorState message={state.message} onRetry={retry} />}
        {state.status === "empty" && <EmptyState title="No results yet">Run <code>tdc dev</code>, then <code>tdc report</code>.</EmptyState>}
        {state.status === "ready" && <Console r={state.data} />}
      </main>
    </div>
  );
}

function Console({ r }: { r: Report }) {
  const [split, setSplit] = useState<"dev" | "heldout">(r.primary);
  const s = (split === "heldout" ? r.heldout : r.dev) ?? r.dev;
  const rows = (split === "heldout" ? r.detect.heldout : r.detect.dev) ?? r.detect.dev;
  const d = s.designs;
  return (
    <>
      <section id="problems" className={styles.hero}>
        <div className={styles.heroText}>
          <h1>The enrolment agent is only as right as the feeds under it.</h1>
          <p className={styles.lede}>
            Six phase 3 studies, {WEEKS} weeks of randomisation, site and participant feeds from three vendor systems, and
            the things that go wrong with them. Today's nightly ETL finds a feed problem at the monthly reconciliation, after
            {" "}{days(d.nightly_etl.days_to_detect.mean)} on average, and the agent raises <b className="num">{num(d.nightly_etl.wrong_alerts.mean, 1)}</b> wrong
            study alerts meanwhile. With contracts, checks and freshness on every delivery the platform finds them after
            {" "}<b className="num">{days(d.platform.days_to_detect.mean)}</b> and the agent is wrong <b className="num">{num(d.platform.wrong_alerts.mean, 1)}</b> times.
          </p>
          {r.heldout && (
            <div className={styles.split} role="radiogroup" aria-label="Which samples">
              {(["heldout", "dev"] as const).map((k) => (
                <button key={k} role="radio" aria-checked={split === k} className={split === k ? styles.on : undefined} onClick={() => setSplit(k)}>
                  {k === "heldout" ? "Held-out samples, run once" : "Development samples"}
                </button>
              ))}
            </div>
          )}
        </div>
        <Timeline rows={rows} days={WEEKS * 7} />
      </section>

      <section id="agent" className={styles.section}>
        <h2>What the agent said, design by design</h2>
        <p className={styles.lead}>Same participants, same files, same incidents. Code decides the alerts from whatever the design delivers; a model only drafts the narrative. A model handed the raw files instead answers {pct(d.llm_alone.answer_accuracy.mean)} of questions right, against {pct(d.platform.answer_accuracy.mean)} on the governed marts.</p>
        <Designs s={s} names={r.names} what={r.what} />
      </section>

      <section id="privacy" className={styles.section}>
        <h2>What an AI can read</h2>
        <p className={styles.lead}>Participant keys are keyed hashes, birth dates are years and comments are scanned and redacted before anything is loaded where an agent reads. The scanner is rules: what it misses on new ways of writing is counted here, not hidden.</p>
        <Privacy s={s} />
      </section>

      <section id="questions" className={styles.section}>
        <h2>Questions study teams ask</h2>
        <p className={styles.lead}>Numbers come from governed metrics; protocol answers come from the vector index, newest version in force first.</p>
        <Answers s={s} kinds={r.kinds} />
      </section>

      <section id="ablations" className={styles.section}>
        <h2>Take one part away</h2>
        <p className={styles.lead}>Each row switches one part of the platform off and runs the same samples. Red cells are where it gets worse.</p>
        <Ablations s={s} names={r.names} />
      </section>

      <section id="claims" className={styles.section}>
        <h2>Claims written before the held-out run</h2>
        <p className={styles.lead}>Each claim reads one number from the report. The held-out samples bring incidents the platform was never built against, and ran once.</p>
        <Claims claims={r.claims} />
      </section>

      <footer className={styles.foot}>
        Simulated: the trials, the vendors, the incidents and the model's behaviour are generated, with the truth kept by
        the generator. Costs are modelled from stated rates. Seeds {s.seeds.join(", ")}.
      </footer>
    </>
  );
}
