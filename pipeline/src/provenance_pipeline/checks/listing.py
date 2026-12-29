from collections import Counter

from src.provenance_pipeline.bids import find_recordings, find_task_labels
from src.provenance_pipeline.checks.base import CheckOutcome, ListingCheck

MAX_FOLDERS_IN_EVIDENCE = 10
MAX_EXAMPLES_IN_EVIDENCE = 3
MAX_LABELS_IN_EVIDENCE = 10


class EmptyFileListing(ListingCheck):
    name = "empty_file_listing"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if listing:
            return CheckOutcome("pass", {})
        summary = metadata.get("summary") or {}
        return CheckOutcome("fail", {"summary_total_files": summary.get("total_files")})


class RecordingsOutsideSubjectFolders(ListingCheck):
    name = "recordings_outside_subject_folders"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        orphans = [r for r in find_recordings(listing) if r.subject_label is None]
        if not orphans:
            return CheckOutcome("pass", {})

        by_folder = Counter(
            r.file_path.split("/")[0] if "/" in r.file_path else "(root)"
            for r in orphans
        )
        return CheckOutcome("fail", {
            "recordings": len(orphans),
            "top_level_folders": dict(by_folder.most_common(MAX_FOLDERS_IN_EVIDENCE)),
            "examples": [r.file_path for r in orphans[:MAX_EXAMPLES_IN_EVIDENCE]],
        })


class TasksFromListing(ListingCheck):
    name = "empty_tasks"
    rule_version = 2

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if not listing:
            return CheckOutcome("pass", {})     # reported by empty_file_listing
        summary = metadata.get("summary")
        labels = find_task_labels(listing)
        evidence = {
            "listing_tasks": labels[:MAX_LABELS_IN_EVIDENCE],
            "summary_tasks": ((summary or {}).get("tasks") or [])[:MAX_LABELS_IN_EVIDENCE],
            "summary_present": summary is not None,
        }
        return CheckOutcome("pass" if labels else "fail", evidence)