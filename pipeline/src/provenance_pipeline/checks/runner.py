from collections import Counter

from src.provenance_pipeline.checks.base import Check
from src.provenance_pipeline.checks.structural import PlaceholderMetadata, EmptyTasks
from src.provenance_pipeline.storage.postgres_store import (
    get_check_definitions,
    upsert_check_result,
)


ALL_CHECKS: list[Check] = [PlaceholderMetadata(), EmptyTasks()]


def run_checks(
    conn,
    run_id: int,
    versions: list[dict],
    checks: list[Check] | None = None,
) -> Counter:
    checks = ALL_CHECKS if checks is None else checks
    definitions = get_check_definitions(conn)
    summary: Counter = Counter()

    runnable = []
    for check in checks:
        definition = definitions.get(check.name)
        if definition is None:
            print(f"  skipping {check.name}: no row in checks table")
            continue
        if definition["rule_version"] != check.rule_version:
            print(
                f"  warning: {check.name} code rule_version={check.rule_version}, "
                f"table says {definition['rule_version']}"
            )
        runnable.append((check, definition))

    for version in versions:
        for check, definition in runnable:
            try:
                outcome = check.run(version["raw_metadata"])
                status, evidence = outcome.status, outcome.evidence
            except Exception as exc:
                status, evidence = "error", {"exception": repr(exc)}

            upsert_check_result(
                conn,
                check_id=definition["id"],
                dataset_version_id=version["id"],
                run_id=run_id,
                status=status,
                severity=definition["default_severity"],
                evidence=evidence,
                rule_version=check.rule_version,
            )
            summary[(check.name, status)] += 1

    return summary