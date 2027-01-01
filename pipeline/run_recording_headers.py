import httpx

from src.provenance_pipeline.ingest.header_sync import sync_recording_headers
from src.provenance_pipeline.storage.postgres_store import (
    create_pipeline_run,
    get_connection,
    get_dataset_versions,
    mark_pipeline_run_failed,
    mark_pipeline_run_success,
)


def _print_progress(external_id: str, recordings: int, stored: int) -> None:
    print(f"  {external_id}: {recordings} recordings ({stored} headers stored so far)")


def run() -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    try:
        versions = get_dataset_versions(conn)
        print("Reading headers of .edf and .bdf recordings in the latest versions")
        with httpx.Client(timeout=90) as client:
            result = sync_recording_headers(conn, client, versions, on_progress=_print_progress)

        for (external_id, reason), count in sorted(result.not_fetched.items()):
            print(f"  NOT FETCHED {external_id}: {count} recordings, {reason}")

        mark_pipeline_run_success(conn, run_id)
        not_fetched = sum(result.not_fetched.values())
        print(f"\nRun {run_id} succeeded: {result.stored} headers stored, {not_fetched} not fetched")
        return {"pipeline_run_id": run_id, "stored": result.stored, "not_fetched": not_fetched}

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    run()
