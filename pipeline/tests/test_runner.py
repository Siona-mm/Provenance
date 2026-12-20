from collections import Counter

from src.provenance_pipeline.checks.base import (
    Check,
    CheckOutcome,
    CrossDatasetCheck,
    ListingCheck,
)
from src.provenance_pipeline.checks.cross_dataset import CandidateDuplicateDatasets
from src.provenance_pipeline.checks.runner import run_checks, summarize
from src.provenance_pipeline.storage.postgres_store import (
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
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


class AlwaysFailsListingCheck(ListingCheck):
    name = "empty_file_listing"
    rule_version = 99

    def run(self, listing, metadata):
        return CheckOutcome("fail", {"files": len(listing)})


class ExplodingListingCheck(ListingCheck):
    name = "empty_file_listing"
    rule_version = 98

    def run(self, listing, metadata):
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

    summary = run_checks(
        db_conn, run_id, versions,
        checks=[ExplodingCheck()], cross_checks=[], listing_checks=[],
    )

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
        db_conn, run_id, versions,
        checks=[], cross_checks=[CandidateDuplicateDatasets()], listing_checks=[],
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
        db_conn, run_id, versions,
        checks=[], cross_checks=[ExplodingCrossCheck()], listing_checks=[],
    )

    assert summary[("candidate_duplicate_datasets", "error")] == 2


def test_listing_check_runs_only_on_versions_that_have_a_listing(db_conn, cleanup_dataset):
    ids = ["test-ds-lc-a", "test-ds-lc-b"]
    for external_id in ids:
        cleanup_dataset(external_id)
    with_listing = _make_version(db_conn, ids[0], "A", 1, [])
    without_listing = _make_version(db_conn, ids[1], "B", 1, [])
    upsert_file_listing(
        db_conn, with_listing["id"], [{"filename": "README", "size": 1, "annexed": False}]
    )
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(
        db_conn, run_id, [with_listing, without_listing],
        checks=[], cross_checks=[], listing_checks=[AlwaysFailsListingCheck()],
    )

    assert summary[("empty_file_listing", "fail")] == 1
    assert summary[("empty_file_listing", "not_evaluated")] == 1
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT dataset_version_id FROM check_results WHERE dataset_version_id = ANY(%s);",
            ([with_listing["id"], without_listing["id"]],),
        )
        assert [row[0] for row in cur.fetchall()] == [with_listing["id"]]


def test_listing_check_exception_is_recorded_as_error(db_conn, cleanup_dataset):
    cleanup_dataset("test-ds-lc-boom")
    version = _make_version(db_conn, "test-ds-lc-boom", "A", 1, [])
    upsert_file_listing(db_conn, version["id"], [])
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(
        db_conn, run_id, [version],
        checks=[], cross_checks=[], listing_checks=[ExplodingListingCheck()],
    )

    assert summary[("empty_file_listing", "error")] == 1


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


def test_cross_checks_run_only_on_the_versions_given_for_them(db_conn, cleanup_dataset):
    for external_id in ["test-ds-xv-a", "test-ds-xv-b"]:
        cleanup_dataset(external_id)
    old = _make_version(db_conn, "test-ds-xv-a", "A", 1, [])
    new = _make_version(db_conn, "test-ds-xv-b", "B", 1, [])
    run_id = create_pipeline_run(db_conn)

    summary = run_checks(
        db_conn, run_id, [old, new],
        checks=[], listing_checks=[],
        cross_checks=[CandidateDuplicateDatasets()], cross_versions=[new],
    )

    assert summary[("candidate_duplicate_datasets", "pass")] == 1
