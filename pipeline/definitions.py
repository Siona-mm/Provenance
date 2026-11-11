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
            "skipped": result["skipped"],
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


eeg_datasets_job = dg.define_asset_job(name="eeg_datasets_job", selection="eeg_datasets")
check_results_job = dg.define_asset_job(name="check_results_job", selection="check_results")

weekly_eeg_datasets_run = dg.ScheduleDefinition(
    name="weekly_refresh_eeg_datasets",
    job=eeg_datasets_job,
    cron_schedule="0 6 * * 1",        
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

weekly_check_results_run = dg.ScheduleDefinition(
    name="weekly_refresh_check_results",
    job=check_results_job,
    cron_schedule="0 7 * * 1",       
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

defs = dg.Definitions(
    assets=[eeg_datasets, check_results],
    jobs=[eeg_datasets_job, check_results_job],
    schedules=[weekly_eeg_datasets_run, weekly_check_results_run],
)