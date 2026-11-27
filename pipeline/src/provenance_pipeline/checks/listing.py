from src.provenance_pipeline.checks.base import CheckOutcome, ListingCheck


class EmptyFileListing(ListingCheck):
    name = "empty_file_listing"
    rule_version = 1

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        if listing:
            return CheckOutcome("pass", {})
        summary = metadata.get("summary") or {}
        return CheckOutcome("fail", {"summary_total_files": summary.get("total_files")})