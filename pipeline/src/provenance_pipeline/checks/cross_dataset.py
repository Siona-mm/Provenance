import re
from collections import defaultdict
from itertools import combinations

from src.provenance_pipeline.checks.base import CheckOutcome, CrossDatasetCheck

SIZE_TOLEARNCE = 0.01


def _normalize_name(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _fields(version: dict) -> tuple[str, int | None, frozenset]:
    metadata = version['raw_metadata']
    summary = metadata.get('summary') or {}
    return(
        _normalize_name(metadata.get('name')),
        summary.get('size'),
        frozenset(summary.get("tasks") or []),
    )

def _size_gap(a: int, b: int) -> float:
    return abs(a-b)/max(a, b)


def find_candidate_duplicates(versions: list[dict]) -> dict[int, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)

    for version in versions:
        normalized_name, _, _ = _fields(version)
        if normalized_name:
            groups[normalized_name].append(version)

    flagged: dict[int, list[dict]] = defaultdict(list)

    for group in groups.values():
        for a, b in combinations(group, 2):
            _, size_a, tasks_a = _fields(a)
            _, size_b, tasks_b = _fields(b)

            if not size_a or not size_b:
                continue
            gap = _size_gap(size_a, size_b)
            if gap > SIZE_TOLEARNCE  or tasks_a != tasks_b:
                continue

            for this, other, other_size in ((a, b, size_b), (b, a, size_a)):
                flagged[this["id"]].append({
                    "external_id": other["external_id"],
                    "name": other["raw_metadata"].get("name"),
                    "size": other_size,
                    "size_gap_pct": round(gap*100, 3),
                })
    return dict(flagged)



class CandidateDuplicateDatasets(CrossDatasetCheck):
    name = "candidate_duplicate_datasets"
    rule_version = 1

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        flagged = find_candidate_duplicates(versions)
        outcomes = {}
        for version in versions:
            candidates = flagged.get(version["id"])
            if candidates:
                outcomes[version["id"]] = CheckOutcome(
                    "warning", {"candidates": candidates}
                )
            else:
                outcomes[version["id"]] = CheckOutcome("pass", {})
        return outcomes