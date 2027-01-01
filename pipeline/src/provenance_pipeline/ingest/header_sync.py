import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from src.provenance_pipeline.edf import HeaderFormatError
from src.provenance_pipeline.ingest.file_listing import (
    RETRY_DELAYS,
    ListingError,
    with_retries,
)
from src.provenance_pipeline.ingest.recording_header import (
    HeaderFetchError,
    fetch_edf_header,
    fetch_file_urls,
)
from src.provenance_pipeline.storage.postgres_store import (
    get_file_listing,
    get_recordings_without_header,
    insert_recording_headers,
)

WORKERS = 8
BATCH_SIZE = 500


@dataclass
class HeaderSyncResult:
    stored: int = 0
    # (external_id, reason) -> recordings that still have no header
    not_fetched: Counter = field(default_factory=Counter)


def sync_recording_headers(
    conn,
    client,
    versions: list[dict],
    fetch_urls=fetch_file_urls,
    fetch_header=fetch_edf_header,
    on_progress=None,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> HeaderSyncResult:
    """
    Read and store the header of every .edf and .bdf recording that has none yet.
    Rows are stored in batches, so an interrupted run continues where it stopped.
    """
    result = HeaderSyncResult()

    for version in versions:
        external_id, label = version["external_id"], version["version_label"]
        recordings = get_recordings_without_header(conn, version["id"])
        if not recordings:
            continue
        try:
            urls = with_retries(
                lambda: fetch_urls(client, external_id, label), sleep, retry_delays
            )
        except (ListingError, ValueError):
            result.not_fetched[(external_id, "no file links")] += len(recordings)
            continue
        sizes = {f["filename"]: f["size"] for f in get_file_listing(conn, version["id"]) or []}

        def fetch(recording: dict) -> tuple[dict | None, str | None]:
            """(row to store, None) or (None, why there is nothing to store)"""
            path = recording["file_path"]
            if path not in urls or path not in sizes:
                return None, "no link to the file"
            row = {"recording_id": recording["id"], "file_size": sizes[path]}
            try:
                header = fetch_header(
                    client, urls[path], path.rpartition(".")[2], sizes[path], sleep, retry_delays
                )
            except HeaderFormatError as exc:
                return {**row, "format_error": str(exc)}, None
            except HeaderFetchError as exc:
                return None, str(exc)
            return {**row, "header": header}, None

        for start in range(0, len(recordings), BATCH_SIZE):
            with ThreadPoolExecutor(WORKERS) as executor:
                outcomes = list(executor.map(fetch, recordings[start:start + BATCH_SIZE]))
            rows = [row for row, _ in outcomes if row is not None]
            insert_recording_headers(conn, rows)
            result.stored += len(rows)
            for _, reason in outcomes:
                if reason is not None:
                    result.not_fetched[(external_id, reason)] += 1

        if on_progress:
            on_progress(external_id, len(recordings), result.stored)

    return result
