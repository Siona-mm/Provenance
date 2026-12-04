from src.provenance_pipeline.bids import find_wrapper_folders
from src.provenance_pipeline.checks.base import CheckOutcome, ListingCheck

MAX_WRAPPERS_IN_EVIDENCE = 10


class EmptyFileListing(ListingCheck):
    name = "empty_file_listing"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if listing:
            return CheckOutcome("pass", {})
        summary = metadata.get("summary") or {}
        return CheckOutcome("fail", {"summary_total_files": summary.get("total_files")})


class NestedBidsRoot(ListingCheck):
    name = "nested_bids_root"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        wrappers = find_wrapper_folders(listing)
        if not wrappers:
            return CheckOutcome("pass", {})
        biggest = sorted(wrappers.items(), key=lambda item: item[1], reverse=True)
        return CheckOutcome("fail", {
            "wrapper_folders": dict(biggest[:MAX_WRAPPERS_IN_EVIDENCE]),
            "wrapper_count": len(wrappers),
        })