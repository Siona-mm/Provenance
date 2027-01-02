from collections import Counter

from src.provenance_pipeline.checks.base import (
    Check,
    CheckOutcome,
    CrossDatasetCheck,
    ListingCheck,
)
from src.provenance_pipeline.checks.cross_dataset import (
    CandidateDuplicateDatasets,
    DuplicateFileOverlap,
    SharedRecordings,
)
from src.provenance_pipeline.checks.listing import (
    EmptyFileListing,
    IncompleteBrainVision,
    MissingRootFiles,
    NoRawRecordings,
    RecordingsOutsideSubjectFolders,
    TasksFromListing,
)
from src.provenance_pipeline.checks.sidecar import SidecarMismatch
from src.provenance_pipeline.checks.structural import PlaceholderMetadata
from src.provenance_pipeline.checks.truncation import TruncatedRecordings
from src.provenance_pipeline.storage.postgres_store import (
    get_check_definitions,
    get_eeg_sidecars,
    get_file_listing,
    get_recording_headers,
    upsert_check_result,
)

# To add a check: write the class, add an instance here, seed a row in `checks`.
# empty_tasks is a listing check since rule version 2, so EmptyTasks is no longer registered.
ALL_CHECKS: list[Check] = [PlaceholderMetadata()]
ALL_LISTING_CHECKS: list[ListingCheck] = [
    EmptyFileListing(),
    RecordingsOutsideSubjectFolders(),
    TasksFromListing(),
    NoRawRecordings(),
    IncompleteBrainVision(),
    MissingRootFiles(),
]


def default_cross_checks(conn) -> list[CrossDatasetCheck]:
    # these read stored listings or headers, so they need the connection
    return [
        CandidateDuplicateDatasets(),
        DuplicateFileOverlap(lambda version_id: get_file_listing(conn, version_id)),
        SharedRecordings(lambda version_id: get_file_listing(conn, version_id)),
        TruncatedRecordings(lambda version_id: get_recording_headers(conn, version_id)),
        SidecarMismatch(
            lambda version_id: get_recording_headers(conn, version_id),
            lambda version_id: get_eeg_sidecars(conn, version_id),
        ),
    ]

def _resolve(check, definitions: dict) -> dict | None:
    """Find the catalog row for a check; None means 'skip it'."""
    definition = definitions.get(check.name)
    if definition is None:
        print(f"  skipping {check.name}: no row in checks table")
        return None
    if definition["rule_version"] != check.rule_version:
        print(
            f"  warning: {check.name} code rule_version={check.rule_version}, "
            f"table says {definition['rule_version']}"
        )
    return definition


def run_checks(
    conn,
    run_id: int,
    versions: list[dict],
    checks: list[Check] | None = None,
    cross_checks: list[CrossDatasetCheck] | None = None,
    listing_checks: list[ListingCheck] | None = None,
    cross_versions: list[dict] | None = None,
) -> Counter:
    checks = ALL_CHECKS if checks is None else checks
    cross_checks = default_cross_checks(conn) if cross_checks is None else cross_checks
    listing_checks = ALL_LISTING_CHECKS if listing_checks is None else listing_checks
    cross_versions = versions if cross_versions is None else cross_versions
    definitions = get_check_definitions(conn)
    summary: Counter = Counter()

    def record(check, definition, version_id, status, evidence):
        upsert_check_result(
            conn,
            check_id=definition["id"],
            dataset_version_id=version_id,
            run_id=run_id,
            status=status,
            severity=definition["default_severity"],
            evidence=evidence,
            rule_version=check.rule_version,
        )
        summary[(check.name, status)] += 1

    # Per-dataset checks: one call per (check, version)
    for check in checks:
        definition = _resolve(check, definitions)
        if definition is None:
            continue
        for version in versions:
            try:
                outcome = check.run(version["raw_metadata"])
                status, evidence = outcome.status, outcome.evidence
            except Exception as exc:
                status, evidence = "error", {"exception": repr(exc)}
            record(check, definition, version["id"], status, evidence)

    # Cross-dataset checks: one call per check, over the latest version of each dataset
    for check in cross_checks:
        definition = _resolve(check, definitions)
        if definition is None:
            continue
        try:
            outcomes = check.run_all(cross_versions)
        except Exception as exc:
            # a crash affects every version, so every version gets an error row
            outcomes = {
                v["id"]: CheckOutcome("error", {"exception": repr(exc)}) for v in cross_versions
            }
        for version in cross_versions:
            outcome = outcomes.get(version["id"]) or CheckOutcome(
                "error", {"exception": "check returned no outcome for this version"}
            )
            record(check, definition, version["id"], outcome.status, outcome.evidence)

    # Listing checks: each version's listing is loaded once, then every check runs on it
    runnable = []
    for check in listing_checks:
        definition = _resolve(check, definitions)
        if definition is not None:
            runnable.append((check, definition))

    if runnable:
        for version in versions:
            listing = get_file_listing(conn, version["id"])
            if listing is None:
                # never fetched, so not evaluated: no result row is written
                for check, _ in runnable:
                    summary[(check.name, "not_evaluated")] += 1
                continue
            for check, definition in runnable:
                try:
                    outcome = check.run(listing, version["raw_metadata"])
                    status, evidence = outcome.status, outcome.evidence
                except Exception as exc:
                    status, evidence = "error", {"exception": repr(exc)}
                record(check, definition, version["id"], status, evidence)

    return summary


def summarize(summary: Counter) -> dict:
    """Reshape {(check, status): n} into JSON-friendly totals."""
    by_status: dict[str, int] = {}
    by_check: dict[str, dict[str, int]] = {}
    for (check_name, status), count in summary.items():
        by_status[status] = by_status.get(status, 0) + count
        by_check.setdefault(check_name, {})[status] = count
    return {"by_status": by_status, "by_check": by_check}
