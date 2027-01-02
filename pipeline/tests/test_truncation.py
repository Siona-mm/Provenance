from src.provenance_pipeline.bids import find_recordings
from src.provenance_pipeline.checks.truncation import TruncatedRecordings
from src.provenance_pipeline.edf import EdfHeader, HeaderFormatError
from src.provenance_pipeline.ingest.file_listing import ListingError
from src.provenance_pipeline.ingest.header_sync import sync_recording_headers
from src.provenance_pipeline.ingest.recording_header import HeaderFetchError
from src.provenance_pipeline.storage.postgres_store import (
    get_recording_headers,
    get_recordings_without_header,
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
    upsert_recordings,
)

HEADER = EdfHeader(
    signals=2, records=10, record_bytes=100, header_bytes=768,
    record_seconds=1.0, signal_labels=["Fz", "Cz"], signal_samples=[25, 25],
)
FULL_SIZE = 768 + 10 * 100


# --- the check ------------------------------------------------------------------


def _row(name, size=FULL_SIZE, records=10, format_error=None) -> dict:
    return {
        "file_path": name, "file_size": size, "format_error": format_error,
        "signals": 2, "records": records, "record_bytes": 100, "header_bytes": 768,
    }


def _run(*rows):
    return TruncatedRecordings({1: list(rows)}.get).run_all([{"id": 1}])[1]


def test_complete_recordings_pass():
    outcome = _run(_row("a.edf"), _row("b.edf"))
    assert (outcome.status, outcome.evidence) == ("pass", {"recordings": 2})


def test_a_version_without_edf_or_bdf_passes_and_says_so():
    outcome = _run()
    assert (outcome.status, outcome.evidence) == ("pass", {"recordings": 0})


def test_one_cut_off_recording_fails_the_version_and_is_listed_first():
    outcome = _run(_row("a.edf", size=FULL_SIZE + 1), _row("b.edf", size=900), _row("c.edf"))

    assert outcome.status == "fail"
    assert outcome.evidence["recordings"] == 3
    assert outcome.evidence["problems"] == {
        "larger than the header says": 1, "smaller than the header says": 1,
    }
    assert outcome.evidence["examples"][0]["recording"] == "b.edf"
    assert outcome.evidence["examples"][0]["expected_size"] == FULL_SIZE


def test_recordings_that_cannot_be_judged_only_warn():
    outcome = _run(
        _row("a.edf", size=None), _row("b.edf", format_error="bad"), _row("c.edf", records=-1),
    )
    assert outcome.status == "warning"
    assert outcome.evidence["problems"] == {
        "header not fetched": 1, "unreadable header": 1, "no record count in the header": 1,
    }


# --- the sync -------------------------------------------------------------------

PATHS = [f"sub-0{i}/eeg/sub-0{i}_task-rest_eeg.{ext}" for i, ext in ((1, "edf"), (2, "bdf"), (3, "set"))]


def _version(db_conn, cleanup_dataset, external_id):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Header test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "1.0.0", {"name": "x"})
    listing = [{"filename": p, "size": FULL_SIZE, "annexed": True} for p in PATHS]
    upsert_file_listing(db_conn, version_id, listing)
    upsert_recordings(db_conn, version_id, find_recordings(listing))
    return {"id": version_id, "external_id": external_id, "version_label": "1.0.0"}


def _sync(db_conn, version, fetch_header, fetch_urls=lambda *args: {p: f"https://x/{p}" for p in PATHS}):
    return sync_recording_headers(
        db_conn, None, [version], fetch_urls=fetch_urls, fetch_header=fetch_header,
        sleep=lambda seconds: None,
    )


def test_headers_of_edf_and_bdf_are_stored_once(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-header-store")
    extensions = []

    def fetch_header(client, url, extension, size, sleep, retry_delays):
        extensions.append(extension)
        return HEADER

    assert _sync(db_conn, version, fetch_header).stored == 2
    assert _sync(db_conn, version, fetch_header).stored == 0
    assert sorted(extensions) == ["bdf", "edf"]

    rows = get_recording_headers(db_conn, version["id"])
    assert [r["file_path"] for r in rows] == PATHS[:2]
    assert rows[0]["records"] == 10
    assert rows[0]["file_size"] == FULL_SIZE
    assert rows[0]["signal_labels"] == ["Fz", "Cz"]
    assert rows[0]["signal_samples"] == [25, 25]


def test_a_bad_header_is_stored_but_a_failed_fetch_is_tried_again(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-header-errors")

    def fetch_header(client, url, extension, size, sleep, retry_delays):
        raise HeaderFormatError("nonsense") if extension == "edf" else HeaderFetchError("HTTP 403")

    result = _sync(db_conn, version, fetch_header)

    assert result.stored == 1
    assert result.not_fetched == {("test-ds-header-errors", "HTTP 403"): 1}
    rows = get_recording_headers(db_conn, version["id"])
    assert rows[0]["format_error"] == "nonsense"
    assert rows[1]["file_size"] is None
    assert [r["file_path"] for r in get_recordings_without_header(db_conn, version["id"])] == [PATHS[1]]


def test_a_dataset_without_file_links_is_reported_and_not_fatal(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-header-nolinks")

    def fails(*args):
        raise ListingError("boom")

    result = _sync(db_conn, version, None, fetch_urls=fails)

    assert result.stored == 0
    assert result.not_fetched == {("test-ds-header-nolinks", "no file links"): 2}


def test_headers_without_signal_details_are_read_again(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-header-old")
    _sync(db_conn, version, lambda *args: HEADER)
    with db_conn.cursor() as cur:
        cur.execute(
            """
            UPDATE recording_headers SET signal_samples = NULL
            WHERE recording_id IN (SELECT id FROM recordings WHERE dataset_version_id = %s);
            """,
            (version["id"],),
        )

    assert _sync(db_conn, version, lambda *args: HEADER).stored == 2
    assert get_recording_headers(db_conn, version["id"])[0]["signal_samples"] == [25, 25]
