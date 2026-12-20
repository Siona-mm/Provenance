import sys

import httpx

from src.provenance_pipeline.ingest.listing_sync import sync_file_listings
from src.provenance_pipeline.storage.postgres_store import (
    get_connection,
    get_versions_missing_listing,
    create_pipeline_run,
    mark_pipeline_run_success,
    mark_pipeline_run_failed,
)


def _print_progress(done: int, total: int, external_id: str) -> None:
    if done % 25 == 0 or done == total:
        print(f"  {done}/{total} (last: {external_id})")


def run(limit: int | None = None) -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    try:
        versions = get_versions_missing_listing(conn, latest_only=False)
        if limit is not None:
            versions = versions[:limit]
        print(f"Fetching file listings for {len(versions)} dataset versions")

        with httpx.Client(timeout=120) as client:
            result = sync_file_listings(conn, client, versions, on_progress=_print_progress)

        for skipped in result.skipped:
            print(f"  SKIPPED {skipped['external_id']}: {skipped['error']}")

        mark_pipeline_run_success(conn, run_id)
        print(
            f"\nRun {run_id} succeeded: {result.fetched} listings saved, "
            f"{len(result.skipped)} skipped, {result.recordings_stored} recordings stored, "
            f"{result.recordings_without_subject} without a subject folder"
        )
        return {
            "pipeline_run_id": run_id,
            "requested": len(versions),
            "fetched": result.fetched,
            "skipped": len(result.skipped),
            "recordings_stored": result.recordings_stored,
            "recordings_without_subject": result.recordings_without_subject,
        }

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else None)
