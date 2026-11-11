from src.provenance_pipeline.ingest.openneuro import fetch_eeg_datasets
from src.provenance_pipeline.storage.postgres_store import (
    get_connection,
    upsert_dataset,
    upsert_dataset_version,
    create_pipeline_run,
    mark_pipeline_run_success,
    mark_pipeline_run_failed,
)

def run(max_datasets: int = 50) -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    new_versions = 0
    already_known = 0

    try:
        result = fetch_eeg_datasets(max_datasets=max_datasets)
        records = result.records
        print(f"Fetched {len(records)} EEG datasets from OpenNeuro ({len(result.skipped)} skipped)")
        for skipped in result.skipped:
            reason = skipped["errors"][0] if skipped["errors"] else ""
            print(f"  SKIPPED {skipped['external_id']}: {reason}")

        for record in records:
            dataset_id = upsert_dataset(conn, record.external_id, record.name)

            raw_metadata = record.model_dump(mode='json')
            version_id, inserted = upsert_dataset_version(conn, dataset_id, "draft", raw_metadata)

            if inserted:
                new_versions+=1
                print(f" NEW {record.external_id} - {record.name}")
            else:
                already_known+=1
                print(f"  seen  {record.external_id} — {record.name}")


        mark_pipeline_run_success(conn, run_id)
        print(
            f"\nRun {run_id} succeeded: "
            f"{new_versions} new versions, {already_known} already known"
        )

        return {
            "pipeline_run_id": run_id,
            "fetched": len(records),
            "new_versions": new_versions,
            "already_known": already_known,
            "skipped": len(result.skipped),
        }

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()



if __name__ == "__main__":
    run()
        