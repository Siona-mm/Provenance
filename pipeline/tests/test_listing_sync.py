import pytest

from src.provenance_pipeline.ingest.file_listing import ListingError
from src.provenance_pipeline.ingest.listing_sync import find_short_listings, sync_file_listings
from src.provenance_pipeline.storage.postgres_store import (
    get_dataset_versions,
    get_file_listing,
    get_versions_missing_listing,
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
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


# --- listings shorter than OpenNeuro's own count ------------------------------


def _snapshot(db_conn, cleanup_dataset, external_id, total_files):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Short listing test")
    metadata = {"name": "x", "summary": {"total_files": total_files}}
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "1.0.0", metadata)
    return next(v for v in get_versions_missing_listing(db_conn) if v["id"] == version_id)


def _sync(db_conn, version, listing, fetch_by_folder):
    return sync_file_listings(
        db_conn, None, [version],
        fetch=lambda client, dataset_id, version_label=None: listing,
        fetch_by_folder=fetch_by_folder,
        sleep=lambda seconds: None,
    )


def _must_not_run(client, dataset_id, version_label):
    raise AssertionError("fetched by folder without a reason")


def test_a_short_listing_is_replaced_by_the_fuller_one(db_conn, cleanup_dataset):
    version = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-short", total_files=3)

    result = _sync(db_conn, version, LISTING[:1], lambda *args: LISTING)

    assert get_file_listing(db_conn, version["id"]) == LISTING
    assert result.recordings_stored == 1
    assert result.rechecked == [{
        "external_id": "test-ds-sync-short", "version_label": "1.0.0",
        "files": 1, "files_by_folder": 3,
    }]


def test_a_short_listing_that_is_complete_is_kept(db_conn, cleanup_dataset):
    # the summary can be the wrong one, as in ds004395 1.0.0
    version = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-complete", total_files=99)

    result = _sync(db_conn, version, LISTING, lambda *args: LISTING)

    assert result.fetched == 1
    assert get_file_listing(db_conn, version["id"]) == LISTING


def test_a_short_listing_is_not_stored_if_it_cannot_be_rechecked(db_conn, cleanup_dataset):
    version = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-norecheck", total_files=99)

    def fails(client, dataset_id, version_label):
        raise ListingError("fetch failed")

    result = _sync(db_conn, version, LISTING, fails)

    assert result.fetched == 0
    assert [s["external_id"] for s in result.skipped] == ["test-ds-sync-norecheck"]
    assert get_file_listing(db_conn, version["id"]) is None


@pytest.mark.parametrize("total_files", [None, 3])
def test_other_listings_are_not_rechecked(db_conn, cleanup_dataset, total_files):
    version = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-normal", total_files)

    result = _sync(db_conn, version, LISTING, _must_not_run)

    assert result.fetched == 1
    assert result.rechecked == []


def test_stored_short_listings_can_be_found_again(db_conn, cleanup_dataset):
    short = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-find-a", total_files=99)
    normal = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-find-b", total_files=3)
    for version in (short, normal):
        upsert_file_listing(db_conn, version["id"], LISTING)

    ids = {short["id"], normal["id"]}
    versions = [v for v in get_dataset_versions(db_conn) if v["id"] in ids]

    assert find_short_listings(db_conn, versions) == [short]


def test_derivatives_do_not_hide_missing_raw_files(db_conn, cleanup_dataset):
    # ds006110 1.2.1: 48,902 files listed, but fewer raw files than OpenNeuro counts
    version = _snapshot(db_conn, cleanup_dataset, "test-ds-sync-deriv", total_files=3)
    derivatives = [
        {"filename": f"derivatives/x/{i}.html", "size": 1, "annexed": False} for i in range(5)
    ]

    result = _sync(
        db_conn, version, LISTING[:1] + derivatives, lambda *args: LISTING + derivatives
    )

    assert len(result.rechecked) == 1
    assert get_file_listing(db_conn, version["id"]) == LISTING + derivatives
