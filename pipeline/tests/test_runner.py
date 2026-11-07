from collections import Counter
from src.provenance_pipeline.checks.base import Check, CrossDatasetCheck
from src.provenance_pipeline.checks.cross_dataset import CandidateDuplicateDatasets
from src.provenance_pipeline.checks.runner import run_checks, summarize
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


class ExplodingCrossCheck(CrossDatasetCheck):
    name = "candidate_duplicate_datasets"
    rule_version = 99

    def run_all(self, versions):
        raise ValueError("boom")


def _make_version(db_conn, external_id, name, size, tasks):
    dataset_id = upsert_dataset(db_conn, external_id, name)
    metadata = {
        "external_id": external_id,
        "name": name,
        "summary": {"size": size, "tasks": tasks},
    }
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", metadata)
    return {
        "id": version_id,
        "external_id": external_id,
        "version_label": "draft",
        "raw_metadata": metadata,
    }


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

    summary = run_checks(db_conn, run_id, versions, checks=[ExplodingCheck()], cross_checks=[])

    assert summary[("placeholder_metadata", "error")] == 1

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT status, evidence FROM check_results WHERE dataset_version_id = %s;",
            (version_id,),
        )
        status, evidence = cur.fetchone()

    assert status == "error"
    assert "boom" in evidence["exception"]


def test_cross_dataset_check_writes_a_row_per_version(db_conn, cleanup_dataset):
    ids = ["test-ds-dup-a", "test-ds-dup-b", "test-ds-dup-c"]
    for external_id in ids:
        cleanup_dataset(external_id)

    versions = [
        _make_version(db_conn, ids[0], "Dataset 1", 1_000_000, []),
        _make_version(db_conn, ids[1], "DataSet1", 1_000_100, []),
        _make_version(db_conn, ids[2], "Unrelated", 5, ["rest"]),
    ]
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(
        db_conn, run_id, versions, checks=[], cross_checks=[CandidateDuplicateDatasets()]
    )

    assert summary[("candidate_duplicate_datasets", "warning")] == 2
    assert summary[("candidate_duplicate_datasets", "pass")] == 1

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM check_results WHERE dataset_version_id = ANY(%s);",
            ([v["id"] for v in versions],),
        )
        assert cur.fetchone()[0] == 3


def test_cross_dataset_check_exception_marks_every_version_as_error(db_conn, cleanup_dataset):
    ids = ["test-ds-crash-a", "test-ds-crash-b"]
    for external_id in ids:
        cleanup_dataset(external_id)

    versions = [
        _make_version(db_conn, ids[0], "A", 100, []),
        _make_version(db_conn, ids[1], "B", 200, []),
    ]
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(
        db_conn, run_id, versions, checks=[], cross_checks=[ExplodingCrossCheck()]
    )

    assert summary[("candidate_duplicate_datasets", "error")] == 2



def test_summarize_groups_counts_by_status_and_by_check():
    summary = Counter({
        ("empty_tasks", "fail"): 3,
        ("empty_tasks", "pass"): 47,
        ("placeholder_metadata", "fail"): 1,
        ("placeholder_metadata", "pass"): 49,
    })

    result = summarize(summary)

    assert result["by_status"] == {"fail": 4, "pass": 96}
    assert result["by_check"]["empty_tasks"] == {"fail": 3, "pass": 47}