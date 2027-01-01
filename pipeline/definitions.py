import dagster as dg

import run_ingestion
import run_checks
import run_file_listings
import run_recording_headers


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
            "skipped": result["skipped"],
            "pipeline_run_id": result["pipeline_run_id"],
        }
    )


@dg.asset(
    deps=[eeg_datasets],
    group_name="provenance",
    description="File trees and recordings for each dataset version, fetched from OpenNeuro",
)
def file_listings() -> dg.MaterializeResult:
    result = run_file_listings.run()
    return dg.MaterializeResult(
        metadata={
            "requested": result["requested"],
            "fetched": result["fetched"],
            "skipped": result["skipped"],
            "rechecked": result["rechecked"],
            "recordings_stored": result["recordings_stored"],
            "recordings_without_subject": result["recordings_without_subject"],
            "pipeline_run_id": result["pipeline_run_id"],
        }
    )


@dg.asset(
    deps=[file_listings],
    group_name="provenance",
    description="Headers and _eeg.json files of the .edf and .bdf recordings in latest versions",
)
def recording_headers() -> dg.MaterializeResult:
    return dg.MaterializeResult(metadata=run_recording_headers.run())


# deps, not an input parameter: the data lives in Postgres and this asset
# reads it from there. deps only sets run order and draws the arrows in the UI.
@dg.asset(
    deps=[eeg_datasets, file_listings, recording_headers],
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
            "not_evaluated": by_status.get("not_evaluated", 0),
            "by_check": result["by_check"],
            "pipeline_run_id": result["pipeline_run_id"],
        }
    )


eeg_datasets_job = dg.define_asset_job(name="eeg_datasets_job", selection="eeg_datasets")
file_listings_job = dg.define_asset_job(name="file_listings_job", selection="file_listings")
recording_headers_job = dg.define_asset_job(
    name="recording_headers_job", selection="recording_headers"
)
check_results_job = dg.define_asset_job(name="check_results_job", selection="check_results")

weekly_eeg_datasets_run = dg.ScheduleDefinition(
    name="weekly_refresh_eeg_datasets",
    job=eeg_datasets_job,
    cron_schedule="0 6 * * 1",        # Mondays 06:00
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

weekly_file_listings_run = dg.ScheduleDefinition(
    name="weekly_refresh_file_listings",
    job=file_listings_job,
    cron_schedule="30 6 * * 1",       # Mondays 06:30, after ingestion
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

weekly_recording_headers_run = dg.ScheduleDefinition(
    name="weekly_refresh_recording_headers",
    job=recording_headers_job,
    cron_schedule="45 6 * * 1",       # Mondays 06:45, after the file listings
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

weekly_check_results_run = dg.ScheduleDefinition(
    name="weekly_refresh_check_results",
    job=check_results_job,
    cron_schedule="0 7 * * 1",        # Mondays 07:00
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

defs = dg.Definitions(
    assets=[eeg_datasets, file_listings, recording_headers, check_results],
    jobs=[eeg_datasets_job, file_listings_job, recording_headers_job, check_results_job],
    schedules=[
        weekly_eeg_datasets_run,
        weekly_file_listings_run,
        weekly_recording_headers_run,
        weekly_check_results_run,
    ],
)
