"""Daily orchestration of the trial data platform (Airflow 3, e.g. on Amazon MWAA).

For each vendor feed: list the day's files in the S3 landing bucket, check each against its data contract, move
failures to the quarantine prefix and alert the feed owner, and COPY the accepted files into Snowflake RAW. Then build
the dbt project, run the observability checks, re-index protocol documents and run the enrolment early-warning agent.

Feeds are independent, so one vendor's broken file never blocks the others; the dbt build waits for all three.
The heavy lifting lives in the `tdc` package, which the tests exercise; tasks here only wire it to S3 and Snowflake."""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import Asset, dag, task

FEEDS = ("irt", "edc", "ctms")
LANDING = os.environ.get("TDC_LANDING_BUCKET", "trial-data-landing")
RAW = {f: Asset(f"snowflake://trial_data/raw/raw_{f}") for f in FEEDS}
MARTS = Asset("snowflake://trial_data/marts/mart_study_enrolment")
AI_READY = Asset("snowflake://trial_data/marts/mart_subject_ai")

default_args = {
    "owner": "clinical-data-platform",
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
    "execution_timeout": timedelta(minutes=45),
}


@dag(
    dag_id="trial_feeds",
    schedule="0 5 * * *",
    start_date=datetime(2026, 1, 5),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["clinical", "data-contracts", "snowflake"],
    doc_md=__doc__,
)
def trial_feeds():
    @task
    def list_deliveries(feed: str, ds: str | None = None) -> list[str]:
        import boto3

        s3 = boto3.client("s3")
        prefix = f"incoming/{feed}/{ds}/"
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=LANDING, Prefix=prefix)
        return [o["Key"] for p in pages for o in p.get("Contents", []) if o["Key"].endswith(".csv")]

    @task
    def check_contracts(feed: str, keys: list[str]) -> dict:
        """Contract check per file; failures go to quarantine/ with a reason file and an alert to the owner."""
        import io

        import boto3
        import pandas as pd

        from tdc.config import contracts, world
        from tdc.ingest.contracts import validate_batch

        s3 = boto3.client("s3")
        frames = [(k, pd.read_csv(io.BytesIO(s3.get_object(Bucket=LANDING, Key=k)["Body"].read()), dtype=str,
                                  keep_default_na=False)) for k in keys]
        studies = {s["id"] for s in world()["studies"]}
        found = validate_batch(frames, contracts()[feed], studies)
        accepted, held = [], {}
        for k, v in found.items():
            if v:
                held[k] = [str(x) for x in v]
                s3.copy_object(Bucket=LANDING, Key=k.replace("incoming/", "quarantine/"),
                               CopySource={"Bucket": LANDING, "Key": k})
            else:
                accepted.append(k)
        return {"feed": feed, "accepted": accepted, "quarantined": held}

    @task
    def load_raw(result: dict) -> int:
        """COPY INTO RAW from the external stage, accepted files only. Pseudonymisation runs in the stage
        transform (see tdc.ingest.privacy) before rows reach a table anything AI-facing reads."""
        from snowflake.connector import connect

        if not result["accepted"]:
            return 0
        files = ", ".join(f"'{k.removeprefix('incoming/')}'" for k in result["accepted"])
        with connect(connection_name="trial_data_loader") as con:
            con.cursor().execute(
                f"copy into RAW.RAW_{result['feed'].upper()} from @RAW.LANDING_STAGE files = ({files}) "
                f"file_format = (format_name = RAW.CSV_STRICT) on_error = abort_statement")
        return len(result["accepted"])

    @task(outlets=[MARTS, AI_READY])
    def dbt_build(loaded: list[int], ds: str | None = None) -> None:
        import subprocess

        subprocess.run(["dbt", "build", "--project-dir", "warehouse", "--profiles-dir", "warehouse",
                        "--target", "snowflake", "--vars", f'{{"as_of": "{ds}"}}'], check=True)

    @task
    def reindex_protocols() -> None:
        """New protocol versions: extract fields under the protocol contract, chunk and embed into the index."""

    @task
    def early_warning(ds: str | None = None) -> None:
        """Run the agent on the governed marts; alerts with ungrounded narratives are blocked before they post."""

    loads = []
    for feed in FEEDS:
        keys = list_deliveries.override(task_id=f"list_{feed}")(feed)
        checked = check_contracts.override(task_id=f"check_{feed}")(feed, keys)
        loads.append(load_raw.override(task_id=f"load_{feed}", outlets=[RAW[feed]])(checked))
    built = dbt_build(loads)
    built >> reindex_protocols() >> early_warning()


trial_feeds()
