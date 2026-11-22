from dataclasses import dataclass, field

from src.provenance_pipeline.bids import find_recordings
from src.provenance_pipeline.ingest.file_listing import ListingError, fetch_file_listing
from src.provenance_pipeline.storage.postgres_store import (
    upsert_file_listing,
    upsert_recordings,
)


@dataclass
class SyncResult:
    fetched: int = 0
    recordings_stored: int = 0
    recordings_without_subject: int = 0
    skipped: list[dict] = field(default_factory=list)


def sync_file_listings(
    conn, client, versions: list[dict], fetch=fetch_file_listing, on_progress=None
) -> SyncResult:
    result = SyncResult()

    for index, version in enumerate(versions, start=1):
        external_id = version["external_id"]
        try:
            listing = fetch(client, external_id)
        except (ListingError, ValueError) as exc:
            # a bad dataset (or a malformed id) is reported, not fatal
            result.skipped.append({"external_id": external_id, "error": str(exc)})
        else:
            upsert_file_listing(conn, version["id"], listing)
            stored, without_subject = upsert_recordings(
                conn, version["id"], find_recordings(listing)
            )
            result.fetched += 1
            result.recordings_stored += stored
            result.recordings_without_subject += without_subject

        if on_progress:
            on_progress(index, len(versions), external_id)

    return result