from src.provenance_pipeline.checks.runner import run_checks, summarize
from src.provenance_pipeline.storage.postgres_store import (
    get_connection,
    get_dataset_versions,
    create_pipeline_run,
    mark_pipeline_run_success,
    mark_pipeline_run_failed,
)


def run() -> dict:
    conn = get_connection()
    run_id = create_pipeline_run(conn)

    try:
        versions = get_dataset_versions(conn, latest_only=False)
        latest = get_dataset_versions(conn)
        print(f"Running checks on {len(versions)} dataset versions ({len(latest)} latest)")

        summary = run_checks(conn, run_id, versions, cross_versions=latest)
        for (check_name, status), count in sorted(summary.items()):
            print(f"  {check_name}: {status} x {count}")

        mark_pipeline_run_success(conn, run_id)
        print(f"\nRun {run_id} succeeded")

        return {
            "pipeline_run_id": run_id,
            "dataset_versions": len(versions),
            **summarize(summary),
        }

    except Exception:
        mark_pipeline_run_failed(conn, run_id)
        print(f"\nRun {run_id} FAILED")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    run()
