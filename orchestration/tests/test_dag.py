"""The DAG parses under Airflow 3 and has the shape the platform depends on. Runs in its own CI job."""
from pathlib import Path

from airflow.dag_processing.dagbag import DagBag

DAGS = Path(__file__).resolve().parents[1] / "dags"


def _dag():
    bag = DagBag(dag_folder=str(DAGS))
    assert not bag.import_errors, bag.import_errors
    return bag.dags["trial_feeds"]


def test_each_feed_is_checked_before_it_loads():
    dag = _dag()
    for feed in ("irt", "edc", "ctms"):
        assert dag.get_task(f"check_{feed}").downstream_task_ids == {f"load_{feed}"}
        assert dag.get_task(f"list_{feed}").downstream_task_ids == {f"check_{feed}"}


def test_dbt_waits_for_every_feed_and_the_agent_runs_last():
    dag = _dag()
    assert dag.get_task("dbt_build").upstream_task_ids == {"load_irt", "load_edc", "load_ctms"}
    assert dag.get_task("early_warning").upstream_task_ids == {"reindex_protocols"}
    assert not dag.catchup and dag.max_active_runs == 1


def test_retries_are_set():
    for t in _dag().tasks:
        assert t.retries == 2
