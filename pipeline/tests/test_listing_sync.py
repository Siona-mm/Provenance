import pytest

from src.provenance_pipeline.ingest.file_listing import ListingError
from src.provenance_pipeline.ingest.listing_sync import sync_file_listings
from src.provenance_pipeline.storage.postgres_store import (
    get_versions_missing_listing,
    upsert_dataset,
    upsert_dataset_version,
)

LISTING = [
    {"filename": "README", "size": 1, "annexed": False},
    {"filename": "sub-01/eeg/sub-01_task-rest_eeg.edf", "size": 9, "annexed": True},
    {"filename": "stray_eeg.edf", "size": 9, "annexed": True},   # no subject folder
]


def _version(db_conn, cleanup_dataset, external_id):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Sync test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", {"name": "x"})
    return {"id": version_id, "external_id": external_id}


def test_failed_dataset_is_skipped_and_the_loop_continues(db_conn, cleanup_dataset):
    good = _version(db_conn, cleanup_dataset, "test-ds-sync-good")
    bad = _version(db_conn, cleanup_dataset, "test-ds-sync-bad")

    def fake_fetch(client, dataset_id, version_label=None):
        if dataset_id == "test-ds-sync-bad":
            raise ListingError("boom")
        return LISTING

   
    result = sync_file_listings(
        db_conn, None, [bad, good], fetch=fake_fetch, sleep=lambda seconds: None
    )

    assert result.fetched == 1
    assert [s["external_id"] for s in result.skipped] == ["test-ds-sync-bad"]
    assert result.recordings_stored == 1
    assert result.recordings_without_subject == 1

    missing = {v["id"] for v in get_versions_missing_listing(db_conn)}
    assert bad["id"] in missing
    assert good["id"] not in missing


def test_malformed_dataset_id_is_skipped_not_fatal(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-badid")

    def fake_fetch(client, dataset_id, version_label=None):
        raise ValueError("Invalid dataset ID")

    result = sync_file_listings(db_conn, None, [version], fetch=fake_fetch)

    assert result.fetched == 0
    assert len(result.skipped) == 1


def test_unexpected_errors_are_not_swallowed(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-crash")

    def fake_fetch(client, dataset_id, version_label=None):
        raise RuntimeError("a bug, not a bad dataset")

    with pytest.raises(RuntimeError):
        sync_file_listings(db_conn, None, [version], fetch=fake_fetch)


def test_progress_callback_runs_once_per_version(db_conn, cleanup_dataset):
    versions = [
        _version(db_conn, cleanup_dataset, "test-ds-sync-p1"),
        _version(db_conn, cleanup_dataset, "test-ds-sync-p2"),
    ]
    calls = []

    sync_file_listings(
        db_conn, None, versions,
        fetch=lambda client, dataset_id, version_label=None: [],
        on_progress=lambda done, total, external_id: calls.append((done, total)),
    )

    assert calls == [(1, 2), (2, 2)]


def test_transient_failure_is_retried_then_succeeds(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-retry")
    attempts, delays = [], []

    def flaky_fetch(client, dataset_id, version_label=None):
        attempts.append(dataset_id)
        if len(attempts) < 3:
            raise ListingError("fetch failed")
        return LISTING

    result = sync_file_listings(
        db_conn, None, [version], fetch=flaky_fetch, sleep=delays.append
    )

    assert result.fetched == 1
    assert result.skipped == []
    assert len(attempts) == 3
    assert delays == [2, 5]


def test_dataset_is_skipped_after_all_attempts_fail(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-giveup")
    attempts = []

    def always_fails(client, dataset_id, version_label=None):
        attempts.append(dataset_id)
        raise ListingError("fetch failed")

    result = sync_file_listings(
        db_conn, None, [version], fetch=always_fails, sleep=lambda seconds: None
    )

    assert len(attempts) == 3
    assert result.fetched == 0
    assert len(result.skipped) == 1


def test_malformed_id_is_not_retried(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-noretry")
    attempts = []

    def bad_id(client, dataset_id, version_label=None):
        attempts.append(dataset_id)
        raise ValueError("Invalid dataset ID")

    result = sync_file_listings(
        db_conn, None, [version], fetch=bad_id, sleep=lambda seconds: None
    )

    assert len(attempts) == 1
    assert len(result.skipped) == 1

def test_the_version_label_is_passed_to_the_fetch_function(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sync-label")
    version["version_label"] = "2.0.0"
    seen = []

    def fake_fetch(client, dataset_id, version_label=None):
        seen.append(version_label)
        return []

    sync_file_listings(db_conn, None, [version], fetch=fake_fetch, sleep=lambda seconds: None)

    assert seen == ["2.0.0"]