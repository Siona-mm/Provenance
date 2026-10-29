from src.provenance_pipeline.checks.base import Check
from src.provenance_pipeline.checks.runner import run_checks
from src.provenance_pipeline.storage.postgres_store import (
    upsert_dataset,
    upsert_dataset_version,
    create_pipeline_run,
)


class ExplodingCheck(Check):
    name = "placeholder_metadata"   
    rule_version = 99              

    def run(self, metadata):
        raise ValueError("boom")


def test_check_exception_is_recorded_as_error(db_conn, cleanup_dataset):
    external_id = "test-ds-runner-error"
    cleanup_dataset(external_id)

    dataset_id = upsert_dataset(db_conn, external_id, "Runner error test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", {"name": "x"})
    versions = [{
        "id": version_id,
        "external_id": external_id,
        "version_label": "draft",
        "raw_metadata": {"name": "x"},
    }]
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(db_conn, run_id, versions, checks=[ExplodingCheck()])

    assert summary[("placeholder_metadata", "error")] == 1

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT status, evidence FROM check_results WHERE dataset_version_id = %s;",
            (version_id,),
        )
        status, evidence = cur.fetchone()

    assert status == "error"
    assert "boom" in evidence["exception"]