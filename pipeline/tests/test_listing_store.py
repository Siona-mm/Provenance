from src.provenance_pipeline.bids import Recording
from src.provenance_pipeline.storage.postgres_store import (
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
    upsert_recordings,
    get_versions_missing_listing,
    get_file_listing,
)



def _version(db_conn, cleanup_dataset, external_id):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Listing test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "draft", {"name": "x"})
    return version_id


def _rec(path, subject="sub-01", session=None):
    return Recording(file_path=path, subject_label=subject, session_label=session, extension="edf")


def _recording_rows(db_conn, version_id):
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT id, file_path, subject_label, session_label "
            "FROM recordings WHERE dataset_version_id = %s ORDER BY file_path;",
            (version_id,),
        )
        return cur.fetchall()


def test_file_listing_is_overwritten_not_duplicated(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-listing-1")
    first = [{"filename": "README", "size": 1, "annexed": False}]
    second = first + [{"filename": "sub-01/eeg/a_eeg.edf", "size": 2, "annexed": True}]

    upsert_file_listing(db_conn, version_id, first)
    upsert_file_listing(db_conn, version_id, second)

    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT file_count, listing FROM dataset_file_listings WHERE dataset_version_id = %s;",
            (version_id,),
        )
        rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0][0] == 2
    assert rows[0][1] == second


def test_versions_missing_listing_excludes_versions_that_have_one(db_conn, cleanup_dataset):
    with_listing = _version(db_conn, cleanup_dataset, "test-ds-listing-2")
    without_listing = _version(db_conn, cleanup_dataset, "test-ds-listing-3")
    upsert_file_listing(db_conn, with_listing, [])        # an empty listing still counts

    missing_ids = {v["id"] for v in get_versions_missing_listing(db_conn)}

    assert without_listing in missing_ids
    assert with_listing not in missing_ids


def test_recordings_are_idempotent_and_keep_their_ids(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-listing-4")
    recs = [_rec("sub-01/eeg/a_eeg.edf"), _rec("sub-02/eeg/b_eeg.edf", subject="sub-02")]

    upsert_recordings(db_conn, version_id, recs)
    first = _recording_rows(db_conn, version_id)
    upsert_recordings(db_conn, version_id, recs)
    second = _recording_rows(db_conn, version_id)

    assert len(first) == 2
    assert first == second                    # same rows, same ids


def test_recordings_missing_from_the_new_listing_are_removed(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-listing-5")

    upsert_recordings(db_conn, version_id, [_rec("a_eeg.edf"), _rec("b_eeg.edf")])
    upsert_recordings(db_conn, version_id, [_rec("a_eeg.edf")])

    assert [r[1] for r in _recording_rows(db_conn, version_id)] == ["a_eeg.edf"]


def test_empty_recordings_list_removes_everything(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-listing-6")

    upsert_recordings(db_conn, version_id, [_rec("a_eeg.edf")])
    upsert_recordings(db_conn, version_id, [])

    assert _recording_rows(db_conn, version_id) == []


def test_recordings_without_a_subject_are_skipped_and_counted(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-listing-7")

    stored, skipped = upsert_recordings(
        db_conn, version_id, [_rec("x_eeg.edf", subject=None), _rec("y_eeg.edf")]
    )

    assert (stored, skipped) == (1, 1)
    assert [r[1] for r in _recording_rows(db_conn, version_id)] == ["y_eeg.edf"]


def test_get_file_listing_returns_the_stored_list_or_none(db_conn, cleanup_dataset):
    with_listing = _version(db_conn, cleanup_dataset, "test-ds-getlisting-1")
    without_listing = _version(db_conn, cleanup_dataset, "test-ds-getlisting-2")
    listing = [{"filename": "README", "size": 1, "annexed": False}]
    upsert_file_listing(db_conn, with_listing, listing)

    assert get_file_listing(db_conn, with_listing) == listing
    assert get_file_listing(db_conn, without_listing) is None


def test_an_empty_listing_is_an_empty_list_not_none(db_conn, cleanup_dataset):
    version_id = _version(db_conn, cleanup_dataset, "test-ds-getlisting-3")
    upsert_file_listing(db_conn, version_id, [])

    assert get_file_listing(db_conn, version_id) == []