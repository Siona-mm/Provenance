import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

from src.provenance_pipeline.bids import find_recordings, find_sidecars
from src.provenance_pipeline.edf import SAMPLE_BYTES
from src.provenance_pipeline.ingest.file_listing import RETRY_DELAYS, ListingError, with_retries
from src.provenance_pipeline.ingest.header_sync import BATCH_SIZE, HeaderSyncResult
from src.provenance_pipeline.ingest.recording_header import (
    HeaderFetchError,
    TemporaryFetchError,
    fetch_file_urls,
)
from src.provenance_pipeline.storage.postgres_store import (
    get_eeg_sidecars,
    get_file_listing,
    insert_eeg_sidecars,
)

WORKERS = 16
MAX_SIDECAR_BYTES = 1_000_000


def fetch_sidecar(client: httpx.Client, url: str) -> dict | None:
    """The JSON object in a small file, or None if it holds something else."""
    try:
        response = client.get(url, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise TemporaryFetchError(f"{type(exc).__name__}: {exc}") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise TemporaryFetchError(f"HTTP {response.status_code}")
    if response.status_code != 200:
        raise HeaderFetchError(f"HTTP {response.status_code}")
    try:
        # Python reads NaN and Infinity, which are not JSON and which Postgres rejects
        content = json.loads(response.content.decode("utf-8-sig"), parse_constant=str)
    except ValueError:
        return None
    return content if isinstance(content, dict) else None


def needed_sidecars(listing: list[dict]) -> list[str]:
    """Every _eeg.json that describes an .edf or .bdf recording, leaving out huge files."""
    sizes = {entry["filename"]: entry["size"] or 0 for entry in listing}
    recordings = [r.file_path for r in find_recordings(listing) if r.extension in SAMPLE_BYTES]
    paths = {path for found in find_sidecars(recordings, sizes).values() for path in found}
    return sorted(path for path in paths if sizes[path] <= MAX_SIDECAR_BYTES)


def sync_eeg_sidecars(
    conn,
    client,
    versions: list[dict],
    fetch_urls=fetch_file_urls,
    fetch=fetch_sidecar,
    on_progress=None,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> HeaderSyncResult:
    """Store every needed _eeg.json that is not stored yet. Works like the header sync."""
    result = HeaderSyncResult(not_fetched=Counter())

    for version in versions:
        external_id, label = version["external_id"], version["version_label"]
        stored = get_eeg_sidecars(conn, version["id"])
        paths = [
            path for path in needed_sidecars(get_file_listing(conn, version["id"]) or [])
            if path not in stored
        ]
        if not paths:
            continue
        try:
            urls = with_retries(lambda: fetch_urls(client, external_id, label), sleep, retry_delays)
        except (ListingError, ValueError):
            result.not_fetched[(external_id, "no file links")] += len(paths)
            continue

        def fetch_one(path: str) -> tuple[tuple | None, str | None]:
            if path not in urls:
                return None, "no link to the file"
            try:
                content = with_retries(
                    lambda: fetch(client, urls[path]),
                    sleep, retry_delays, retry_on=TemporaryFetchError,
                )
            except HeaderFetchError as exc:
                return None, str(exc)
            return (path, content), None

        for start in range(0, len(paths), BATCH_SIZE):
            with ThreadPoolExecutor(WORKERS) as executor:
                outcomes = list(executor.map(fetch_one, paths[start:start + BATCH_SIZE]))
            rows = [row for row, _ in outcomes if row is not None]
            insert_eeg_sidecars(conn, version["id"], rows)
            result.stored += len(rows)
            for _, reason in outcomes:
                if reason is not None:
                    result.not_fetched[(external_id, reason)] += 1

        if on_progress:
            on_progress(external_id, len(paths), result.stored)

    return result
