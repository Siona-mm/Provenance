import re
from collections import defaultdict
from itertools import combinations
from typing import Callable

from src.provenance_pipeline.bids import find_signal_files
from src.provenance_pipeline.listing_compare import compare_listings
from src.provenance_pipeline.checks.base import CheckOutcome, CrossDatasetCheck

SIZE_TOLEARNCE = 0.01
# Share of the larger dataset's recordings that must match. On 486 datasets every
# pair was either at 0.97 or above, or at 0.06 or below, so the exact value is not critical.
SAME_RECORDINGS_SHARE = 0.5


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


def find_shared_recordings(signal_files: dict[int, set]) -> dict[tuple[int, int], int]:
    """How many (path, size) entries each pair of versions shares; pairs with none are left out."""
    holders: dict[tuple, list[int]] = defaultdict(list)
    for version_id, files in signal_files.items():
        for file in files:
            holders[file].append(version_id)

    shared: dict[tuple[int, int], int] = defaultdict(int)
    for version_ids in holders.values():
        for pair in combinations(sorted(version_ids), 2):
            shared[pair] += 1
    return dict(shared)


def group_linked(pairs: list[tuple[int, int]]) -> dict[int, set[int]]:
    """Join pairs that have a member in common; maps each member to its whole group."""
    groups: dict[int, set[int]] = {}
    for a, b in pairs:
        merged = groups.get(a, {a}) | groups.get(b, {b})
        for member in merged:
            groups[member] = merged
    return groups


class SharedRecordings(CrossDatasetCheck):
    """
    Groups datasets that hold the same raw recordings, whatever they are called.
    The share is taken of the larger dataset, so one that reuses a single
    recording from a big study is a partial overlap and not a duplicate of it.
    """
    name = "shared_recordings"
    rule_version = 1

    def __init__(self, load_listing: Callable[[int], list[dict] | None]):
        self.load_listing = load_listing

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        external_ids = {v["id"]: v["external_id"] for v in versions}
        signal_files = {}
        not_compared = {}
        for version_id in external_ids:
            # only the signal files are kept, so one listing is in memory at a time
            listing = self.load_listing(version_id)
            if listing is None:
                not_compared[version_id] = "no stored listing"
                continue
            signal_files[version_id] = find_signal_files(listing)
            if not signal_files[version_id]:
                not_compared[version_id] = "no raw EEG files"

        matches: dict[int, list[dict]] = defaultdict(list)
        partial: dict[int, list[dict]] = defaultdict(list)
        same_pairs = []
        for (a, b), count in find_shared_recordings(signal_files).items():
            share = count / max(len(signal_files[a]), len(signal_files[b]))
            is_same = share >= SAME_RECORDINGS_SHARE
            if is_same:
                same_pairs.append((a, b))
            for this, other in ((a, b), (b, a)):
                (matches if is_same else partial)[this].append({
                    "external_id": external_ids[other],
                    "shared": count,
                    "recordings_other": len(signal_files[other]),
                    "share_of_larger": round(share, 3),
                })

        groups = group_linked(same_pairs)
        outcomes = {}
        for version_id in external_ids:
            if version_id in not_compared:
                outcomes[version_id] = CheckOutcome(
                    "pass", {"compared": False, "reason": not_compared[version_id]}
                )
                continue
            evidence = {"compared": True, "recordings": len(signal_files[version_id])}
            if version_id in partial:
                evidence["partial_overlaps"] = sorted(
                    partial[version_id], key=lambda m: m["external_id"]
                )
            if version_id in groups:
                evidence["group"] = sorted(external_ids[i] for i in groups[version_id])
                evidence["matches"] = sorted(
                    matches[version_id], key=lambda m: m["external_id"]
                )
            outcomes[version_id] = CheckOutcome(
                "warning" if version_id in groups else "pass", evidence
            )
        return outcomes
