import time
from dataclasses import dataclass, field

from src.provenance_pipeline.bids import count_raw_files, find_recordings
from src.provenance_pipeline.ingest.file_listing import (
    ListingError,
    fetch_file_listing,
    fetch_file_listing_by_folder,
)
from src.provenance_pipeline.storage.postgres_store import (
    get_dataset_versions,
    get_file_listing,
    upsert_file_listing,
    upsert_recordings,
)


RETRY_DELAYS = (2, 5)


@dataclass
class SyncResult:
    fetched: int = 0
    recordings_stored: int = 0
    recordings_without_subject: int = 0
    skipped: list[dict] = field(default_factory=list)
    # listings with fewer raw files than OpenNeuro counts, which were fetched again by folder
    rechecked: list[dict] = field(default_factory=list)


def _fetch_with_retries(fetch, client, external_id, version_label, sleep, retry_delays):
    """
    Call fetch, retrying ListingError with a delay between attempts.
    The last ListingError is re-raised. ValueError (a malformed id) is never retried.
    """
    for attempt in range(len(retry_delays) + 1):
        try:
            return fetch(client, external_id, version_label)
        except ListingError:
            if attempt == len(retry_delays):
                raise
            sleep(retry_delays[attempt])


def _looks_short(listing: list[dict], version: dict) -> bool:
    """
    OpenNeuro's summary counts mostly raw files, so a complete listing has at least
    that many. Derivatives are left out of the count, because a large derivatives
    folder would hide missing raw files. This is only a hint: the summary can be the
    wrong one. Drafts can't be rechecked, since that request needs a snapshot tag.
    """
    expected = version.get("summary_total_files")
    is_snapshot = version.get("version_label") not in (None, "draft")
    return is_snapshot and expected is not None and count_raw_files(listing) < expected


def find_short_listings(conn, versions: list[dict] | None = None) -> list[dict]:
    """
    Stored versions whose listing looks short, in the form sync_file_listings takes.
    Looks at every stored version unless given some.
    """
    if versions is None:
        versions = get_dataset_versions(conn, latest_only=False)
    short = []
    for version in versions:
        target = {
            "id": version["id"],
            "external_id": version["external_id"],
            "version_label": version["version_label"],
            "summary_total_files": (version["raw_metadata"].get("summary") or {}).get("total_files"),
        }
        listing = get_file_listing(conn, version["id"])
        if listing is not None and _looks_short(listing, target):
            short.append(target)
    return short


def sync_file_listings(
    conn,
    client,
    versions: list[dict],
    fetch=fetch_file_listing,
    fetch_by_folder=fetch_file_listing_by_folder,
    on_progress=None,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> SyncResult:
    result = SyncResult()

    for index, version in enumerate(versions, start=1):
        external_id = version["external_id"]
        try:
            listing = _fetch_with_retries(
                fetch, client, external_id, version.get("version_label"), sleep, retry_delays
            )
            if _looks_short(listing, version):
                # if this request fails the version is skipped: a listing that may be
                # incomplete is not stored
                by_folder = _fetch_with_retries(
                    fetch_by_folder, client, external_id, version["version_label"],
                    sleep, retry_delays,
                )
                result.rechecked.append({
                    "external_id": external_id,
                    "version_label": version["version_label"],
                    "files": len(listing),
                    "files_by_folder": len(by_folder),
                })
                if len(by_folder) > len(listing):
                    listing = by_folder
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
