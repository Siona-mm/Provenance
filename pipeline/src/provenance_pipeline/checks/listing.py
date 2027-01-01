from collections import Counter

from src.provenance_pipeline.bids import (
    IGNORED_FOLDERS,
    RECORDING_EXTENSIONS,
    find_incomplete_brainvision,
    find_recordings,
    find_task_labels,
)
from src.provenance_pipeline.checks.base import CheckOutcome, ListingCheck

MAX_FOLDERS_IN_EVIDENCE = 10
MAX_EXAMPLES_IN_EVIDENCE = 3
MAX_LABELS_IN_EVIDENCE = 10

DESCRIPTION_NAME = "dataset_description.json"
README_NAMES = {"README", "README.md", "README.rst", "README.txt"}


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


class NoRawRecordings(ListingCheck):
    """
    Fails when a version has files but no raw EEG recording. The evidence tells
    the causes apart: EEG files without the `_eeg` ending, only processed EEG,
    or no EEG file at all.

    It only warns when the listing is shorter than OpenNeuro's own file count,
    because then the recordings may exist and be missing from the listing.
    """
    name = "no_raw_recordings"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if not listing:
            return CheckOutcome("pass", {})    # reported by empty_file_listing

        recordings = find_recordings(listing)
        if recordings:
            return CheckOutcome("pass", {"recordings": len(recordings)})

        misnamed, processed = [], 0
        for entry in listing:
            path = entry.get("filename") or ""
            *folders, name = path.split("/")
            if entry.get("directory") or name.rpartition(".")[2] not in RECORDING_EXTENSIONS:
                continue
            if any(folder in IGNORED_FOLDERS for folder in folders):
                processed += 1
            else:
                misnamed.append(path)

        summary_total = (metadata.get("summary") or {}).get("total_files")
        listing_incomplete = summary_total is not None and len(listing) < summary_total

        return CheckOutcome("warning" if listing_incomplete else "fail", {
            "files": len(listing),
            "summary_total_files": summary_total,
            "listing_incomplete": listing_incomplete,
            "misnamed_eeg_files": len(misnamed),
            "misnamed_examples": sorted(misnamed)[:3],
            "processed_eeg_files": processed,
        })


class IncompleteBrainVision(ListingCheck):
    """
    BIDS requires a .vhdr, .vmrk and .eeg for every BrainVision recording. Without
    the .eeg or the .vhdr the signal is lost or can't be read, so that fails. Without
    only the .vmrk the signal is still there and the event markers are not, so that warns.
    """
    name = "incomplete_brainvision"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        incomplete = find_incomplete_brainvision(listing)
        if not incomplete:
            return CheckOutcome("pass", {})

        unreadable = [stem for stem, missing in incomplete.items() if missing != ["vmrk"]]
        # the worst cases first, so the capped examples show them
        examples = unreadable + [stem for stem in incomplete if stem not in unreadable]
        return CheckOutcome("fail" if unreadable else "warning", {
            "missing_signal_or_header": len(unreadable),
            "missing_markers_only": len(incomplete) - len(unreadable),
            "examples": [
                {"recording": stem, "missing": incomplete[stem]}
                for stem in examples[:MAX_EXAMPLES_IN_EVIDENCE]
            ],
        })


class MissingRootFiles(ListingCheck):
    """
    BIDS requires dataset_description.json at the top of a dataset, so that fails.
    It only recommends a README, so a missing one warns.
    """
    name = "missing_root_files"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if not listing:
            return CheckOutcome("pass", {})    # reported by empty_file_listing

        # a file in a folder keeps its slashes, so only root files can match
        names = {entry.get("filename") for entry in listing}
        missing = []
        if DESCRIPTION_NAME not in names:
            missing.append(DESCRIPTION_NAME)
        if names.isdisjoint(README_NAMES):
            missing.append("README")

        if not missing:
            return CheckOutcome("pass", {})
        status = "fail" if DESCRIPTION_NAME in missing else "warning"
        return CheckOutcome(status, {"missing": missing})
