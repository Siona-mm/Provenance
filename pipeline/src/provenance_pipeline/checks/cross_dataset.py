import re
from collections import defaultdict
from itertools import combinations
from typing import Callable

from src.provenance_pipeline.listing_compare import compare_listings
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

class DuplicateFileOverlap(CrossDatasetCheck):
    name = "duplicate_file_overlap"
    rule_version = 1

    def __init__(self, load_listing: Callable[[int], list[dict] | None]):
        self.load_listing = load_listing

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        flagged = find_candidate_duplicates(versions)   # same rule as the other check
        by_external_id = {v["external_id"]: v for v in versions}
        cache: dict[int, list[dict] | None] = {}

        def listing_for(version_id: int):
            if version_id not in cache:
                cache[version_id] = self.load_listing(version_id)
            return cache[version_id]

        outcomes = {}
        for version in versions:
            candidates = flagged.get(version["id"])
            if not candidates:
                outcomes[version["id"]] = CheckOutcome("pass", {})
                continue

            this_listing = listing_for(version["id"])
            evidence = []
            for candidate in candidates:
                partner = by_external_id.get(candidate["external_id"])
                other_listing = listing_for(partner["id"]) if partner else None
                if this_listing is None or other_listing is None:
                    evidence.append({"external_id": candidate["external_id"], "compared": False})
                    continue
                result = compare_listings(this_listing, other_listing)
                evidence.append({
                    "external_id": candidate["external_id"],
                    "compared": True,
                    "files_this": result["files_a"],
                    "files_other": result["files_b"],
                    "same_path": result["same_path"],
                    "same_path_and_size": result["same_path_and_size"],
                })
            outcomes[version["id"]] = CheckOutcome("warning", {"candidates": evidence})
        return outcomes