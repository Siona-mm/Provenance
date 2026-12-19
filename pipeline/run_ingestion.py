import httpx

from src.provenance_pipeline.ingest.openneuro import fetch_eeg_datasets
from src.provenance_pipeline.ingest.snapshot import SnapshotError, fetch_snapshot_record
from src.provenance_pipeline.storage.postgres_store import (
    get_connection,
    get_known_versions,
    upsert_dataset,
    upsert_dataset_version,
    create_pipeline_run,
    mark_pipeline_run_success,
    mark_pipeline_run_failed,
)


def run() -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    new_versions = 0
    already_known = 0
    snapshot_failures: list[dict] = []

    try:
        result = fetch_eeg_datasets()
        records = result.records
        print(f"Fetched {len(records)} EEG datasets from OpenNeuro ({len(result.skipped)} skipped)")
        for skipped in result.skipped:
            reason = skipped["errors"][0] if skipped["errors"] else ""
            print(f"  SKIPPED {skipped['external_id']}: {reason}")

        known = get_known_versions(conn)

        with httpx.Client(timeout=120) as client:
            for record in records:
                dataset_id = upsert_dataset(conn, record.external_id, record.name)
                label = record.snapshot_tag or "draft"

                if (record.external_id, label) in known:
                    already_known += 1
                    continue

                if record.snapshot_tag:
                    try:
                        record = fetch_snapshot_record(client, record)
                    except (SnapshotError, ValueError) as exc:
                        snapshot_failures.append({"external_id": record.external_id, "error": str(exc)})
                        print(f"  SNAPSHOT FAILED {record.external_id}@{label}: {exc}")
                        continue

                upsert_dataset_version(conn, dataset_id, label, record.model_dump(mode="json"))
                new_versions += 1
                print(f"  NEW   {record.external_id}@{label} - {record.name}")

        mark_pipeline_run_success(conn, run_id)
        print(
            f"\nRun {run_id} succeeded: {new_versions} new versions, "
            f"{already_known} already known, {len(snapshot_failures)} snapshot failures"
        )
        return {
            "pipeline_run_id": run_id,
            "fetched": len(records),
            "new_versions": new_versions,
            "already_known": already_known,
            "skipped": len(result.skipped) + len(snapshot_failures),
        }

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    run()