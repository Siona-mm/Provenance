import dagster as dg

import run_ingestion
import run_checks


@dg.asset(
    group_name="provenance",
    description="EEG dataset metadata ingested from OpenNeuro into Postgres",
)
def eeg_datasets() -> None:
    run_ingestion.run()


@dg.asset(
    deps=[eeg_datasets],
    group_name="provenance",
    description="Quality check results for every stored dataset version",
)
def check_results() -> None:
    run_checks.run()


defs = dg.Definitions(assets=[eeg_datasets, check_results])