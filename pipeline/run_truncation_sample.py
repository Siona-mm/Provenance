"""
Trial of the cut-off file check: compares the smallest .edf and .bdf of each dataset
with the size its header promises. Reads headers only and stores nothing.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

from src.provenance_pipeline.bids import find_recordings
from src.provenance_pipeline.edf import SAMPLE_BYTES, HeaderFormatError, compare_size
from src.provenance_pipeline.ingest.recording_header import HeaderFetchError, fetch_edf_header
from src.provenance_pipeline.storage.postgres_store import (
    get_connection,
    get_dataset_versions,
    get_file_listing,
)

WORKERS = 4


def pick_recordings(listing: list[dict]) -> list[tuple[str, int]]:
    """(path, size) of the smallest recording of each format: the likeliest to be cut off."""
    sizes = {entry["filename"]: entry["size"] for entry in listing}
    picked = []
    for extension in SAMPLE_BYTES:
        paths = [r.file_path for r in find_recordings(listing) if r.extension == extension]
        if paths:
            path = min(paths, key=lambda p: (sizes[p], p))
            picked.append((path, sizes[path]))
    return picked


def run() -> Counter:
    conn = get_connection()
    try:
        sample = [
            (version["external_id"], path, size)
            for version in get_dataset_versions(conn)
            for path, size in pick_recordings(get_file_listing(conn, version["id"]) or [])
        ]
    finally:
        conn.close()
    print(f"Reading {len(sample)} headers")

    with httpx.Client(timeout=30) as client:
        def check(item):
            try:
                return compare_size(fetch_edf_header(client, *item), item[2])
            except HeaderFormatError as exc:
                return "unreadable", {"reason": str(exc)}
            except HeaderFetchError as exc:
                return "not checked", {"reason": str(exc)}

        with ThreadPoolExecutor(WORKERS) as executor:
            outcomes = list(executor.map(check, sample))

    for (external_id, path, _), (status, evidence) in zip(sample, outcomes):
        if status != "pass":
            print(f"  {status.upper()} {external_id} {path}: {evidence}")
    totals = Counter(status for status, _ in outcomes)
    print(dict(totals))
    return totals


if __name__ == "__main__":
    run()
