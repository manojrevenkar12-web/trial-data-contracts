# Held-out log

The held-out samples (seeds 101–105) were run once, on 6 December 2026, after `configs/evals.yml` was committed.
`reports/heldout.lock` holds the hashes of every decision file; `tdc check` fails if one changes.

**16 of 21 pre-registered claims held.** Five did not.

## What failed

### Wrong study alerts: 6.4 a sample, against a claim of at most 3
Still fewer than today (11.4) and the model alone (9.8), but double the development figure. Almost all of it is the
Japan outage. Japan's randomisation files ran 24 days late for four weeks. While they were missing, the freshness
check flagged Japan as stale and the nowcast filled the gap, but with the rate from before the gap, which was low
because sites were still ramping up. Then on-time files resumed while the 24-day backlog was still in transit. The
freshness check looks at the newest extract accepted, so Japan looked fresh, and three weeks of missing
randomisations read as a slowdown in every study with Japanese sites.

The lesson: freshness is not completeness. The check should track, per country, the oldest extract day with no
accepted file (a completeness watermark), and nowcast from it. That change is not applied: it would change a locked
decision file.

The rest is one week on the old CO304 target. The amendment was worded as prose, the extractor could not read it, the
contract held the previous version in force and a curator entered the fields seven days later. That is the
`current_protocol` claim working as designed (7 study-days, within its 14).

### Problems found two weeks sooner than today: 8.6 days sooner, against 14
The platform found every held-out problem in 1.6 days on average, as in development. Today's pipeline found them
faster than in development (26 days against 40) because it raised more false alerts, and an investigated false alert
sometimes turns up the cause. The claim compared against a moving baseline; the absolute claim (`found_within_a_week`)
held.

### Identifiers in comments: 48% of today's, against a claim of under 10%
No full birth date reached the AI layer (that claim held), but the free-text scanner is rules built for how the
development data writes identifiers ("Patient Marie Martin, DOB 16/03/1958"). Spanish site staff wrote shorthand:
initials ("pt S.M."), lower-case names, two-digit years ("16 Aug 66"). The scanner still caught enough to raise the
problem within a day, so the sites were retrained a week later, but 273 records a sample carried an identifier into
the AI layer before that. A rules scanner is not enough on free text; a named-entity model, or not loading free text
into AI-facing tables at all, would be.

### Answers beat the model alone by 10 points: 9.8 points
92.5% against 76.7%; the lower end of the interval was 9.8 points. A near miss on a threshold I set from development.

### Running cost at most a tenth of today's: 10.02%
€2,603 against €25,988. The false alerts above cost analyst time to investigate, and the new incidents cost triage
time. A near miss.

## What held that might not have
- Every held-out problem was found, in every sample, including the renamed column and the new country's code format,
  neither of which the platform was built against. The contract caught both on the first file.
- The new country cost about 3 good files held back a sample until the contract was updated, then they were replayed.
- No narrative with an invented number reached a reader; the grounding check blocked them.
- Incremental models read 8% of the rows a full refresh reads.

## Not changed after the run
Thresholds, the freshness check and the scanner are as they were when locked. The fixes above are described, not
applied.
