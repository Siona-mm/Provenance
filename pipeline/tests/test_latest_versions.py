from src.provenance_pipeline.storage.postgres_store import (
    get_dataset_versions,
    get_known_versions,
    get_versions_missing_listing,
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
)

OLD = {"snapshot_created": "2023-01-12T14:43:59.000Z"}
NEW = {"snapshot_created": "2023-06-01T03:35:20.000Z"}


def _two_versions(db_conn, cleanup_dataset, external_id, newest_first):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Latest test")
    order = [("2.0.0", NEW), ("1.0.0", OLD)] if newest_first else [("1.0.0", OLD), ("2.0.0", NEW)]
    ids = {}
    for label, metadata in order:
        ids[label], _ = upsert_dataset_version(db_conn, dataset_id, label, metadata)
    return ids


def test_only_the_newest_snapshot_is_returned_whatever_the_insert_order(db_conn, cleanup_dataset):
    for newest_first, external_id in [(True, "test-ds-latest-a"), (False, "test-ds-latest-b")]:
        ids = _two_versions(db_conn, cleanup_dataset, external_id, newest_first)

        mine = [v for v in get_dataset_versions(db_conn) if v["external_id"] == external_id]

        assert [v["id"] for v in mine] == [ids["2.0.0"]]


def test_missing_listing_considers_only_the_latest_version(db_conn, cleanup_dataset):
    ids = _two_versions(db_conn, cleanup_dataset, "test-ds-latest-c", newest_first=False)

    mine = [v for v in get_versions_missing_listing(db_conn) if v["external_id"] == "test-ds-latest-c"]
    assert mine == [{
        "id": ids["2.0.0"], "external_id": "test-ds-latest-c", "version_label": "2.0.0",
        "summary_total_files": None,
    }]

    upsert_file_listing(db_conn, ids["2.0.0"], [])
    assert [v for v in get_versions_missing_listing(db_conn) if v["external_id"] == "test-ds-latest-c"] == []


def test_known_versions_contains_every_stored_label(db_conn, cleanup_dataset):
    _two_versions(db_conn, cleanup_dataset, "test-ds-latest-d", newest_first=True)

    known = get_known_versions(db_conn)

    assert ("test-ds-latest-d", "1.0.0") in known
    assert ("test-ds-latest-d", "2.0.0") in known


def test_every_version_is_returned_oldest_first_when_asked(db_conn, cleanup_dataset):
    ids = _two_versions(db_conn, cleanup_dataset, "test-ds-latest-e", newest_first=True)

    mine = [v for v in get_dataset_versions(db_conn, latest_only=False)
            if v["external_id"] == "test-ds-latest-e"]

    assert [v["id"] for v in mine] == [ids["1.0.0"], ids["2.0.0"]]


def test_missing_listing_can_cover_every_version_newest_first(db_conn, cleanup_dataset):
    ids = _two_versions(db_conn, cleanup_dataset, "test-ds-latest-f", newest_first=False)

    mine = [v["id"] for v in get_versions_missing_listing(db_conn, latest_only=False)
            if v["external_id"] == "test-ds-latest-f"]

    assert mine == [ids["2.0.0"], ids["1.0.0"]]
