import dagster as dg

import run_ingestion
import run_checks


@dg.asset(
    group_name="provenance",
    description="EEG dataset metadata ingested from OpenNeuro into Postgres",
)
def eeg_datasets() -> dg.MaterializeResult:
    result = run_ingestion.run()
    return dg.MaterializeResult(
        metadata={
            "fetched": result["fetched"],
            "new_versions": result["new_versions"],
            "already_known": result["already_known"],
            "pipeline_run_id": result["pipeline_run_id"],
        }
    )


@dg.asset(
    deps=[eeg_datasets],
    group_name="provenance",
    description="Quality check results for every stored dataset version",
)
def check_results() -> dg.MaterializeResult:
    result = run_checks.run()
    by_status = result["by_status"]
    return dg.MaterializeResult(
        metadata={
            "dataset_versions": result["dataset_versions"],
            "pass": by_status.get("pass", 0),
            "fail": by_status.get("fail", 0),
            "warning": by_status.get("warning", 0),
            "error": by_status.get("error", 0),
            "by_check": result["by_check"],
            "pipeline_run_id": result["pipeline_run_id"],
        }
    )


defs = dg.Definitions(assets=[eeg_datasets, check_results])