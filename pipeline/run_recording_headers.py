import httpx

from src.provenance_pipeline.ingest.header_sync import sync_recording_headers
from src.provenance_pipeline.ingest.sidecar_sync import sync_eeg_sidecars
from src.provenance_pipeline.storage.postgres_store import (
    create_pipeline_run,
    get_connection,
    get_dataset_versions,
    mark_pipeline_run_failed,
    mark_pipeline_run_success,
)


def _print_progress(external_id: str, files: int, stored: int) -> None:
    print(f"  {external_id}: {files} files ({stored} stored so far)")


def run() -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    try:
        versions = get_dataset_versions(conn)
        print("Reading headers of .edf and .bdf recordings in the latest versions")
        with httpx.Client(timeout=90) as client:
            headers = sync_recording_headers(conn, client, versions, on_progress=_print_progress)
            print("Reading the _eeg.json files that describe them")
            sidecars = sync_eeg_sidecars(conn, client, versions, on_progress=_print_progress)

        for kind, result in (("headers", headers), ("_eeg.json files", sidecars)):
            for (external_id, reason), count in sorted(result.not_fetched.items()):
                print(f"  NOT FETCHED {external_id}: {count} {kind}, {reason}")

        mark_pipeline_run_success(conn, run_id)
        totals = {
            "headers_stored": headers.stored,
            "headers_not_fetched": sum(headers.not_fetched.values()),
            "sidecars_stored": sidecars.stored,
            "sidecars_not_fetched": sum(sidecars.not_fetched.values()),
        }
        print(f"\nRun {run_id} succeeded: {totals}")
        return {"pipeline_run_id": run_id, **totals}

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    run()
