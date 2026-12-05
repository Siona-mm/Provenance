from collections import Counter

from src.provenance_pipeline.checks.base import (
    Check,
    CheckOutcome,
    CrossDatasetCheck,
    ListingCheck,
)
from src.provenance_pipeline.checks.cross_dataset import CandidateDuplicateDatasets
from src.provenance_pipeline.checks.listing import (
    EmptyFileListing,
    RecordingsOutsideSubjectFolders,
)
from src.provenance_pipeline.checks.structural import PlaceholderMetadata, EmptyTasks
from src.provenance_pipeline.storage.postgres_store import (
    get_check_definitions,
    get_file_listing,
    upsert_check_result,
)


ALL_CHECKS: list[Check] = [PlaceholderMetadata(), EmptyTasks()]
ALL_CROSS_DATASET_CHECKS: list[CrossDatasetCheck] = [CandidateDuplicateDatasets()]
ALL_LISTING_CHECKS: list[ListingCheck] = [EmptyFileListing(), RecordingsOutsideSubjectFolders()]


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
) -> Counter:
    checks = ALL_CHECKS if checks is None else checks
    cross_checks = ALL_CROSS_DATASET_CHECKS if cross_checks is None else cross_checks
    listing_checks = ALL_LISTING_CHECKS if listing_checks is None else listing_checks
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

    
    for check in cross_checks:
        definition = _resolve(check, definitions)
        if definition is None:
            continue
        try:
            outcomes = check.run_all(versions)
        except Exception as exc:
           
            outcomes = {
                v["id"]: CheckOutcome("error", {"exception": repr(exc)}) for v in versions
            }
        for version in versions:
            outcome = outcomes.get(version["id"]) or CheckOutcome(
                "error", {"exception": "check returned no outcome for this version"}
            )
            record(check, definition, version["id"], outcome.status, outcome.evidence)

    
    runnable = []
    for check in listing_checks:
        definition = _resolve(check, definitions)
        if definition is not None:
            runnable.append((check, definition))

    if runnable:
        for version in versions:
            listing = get_file_listing(conn, version["id"])
            if listing is None:
                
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