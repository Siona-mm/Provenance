from collections import Counter
from typing import Callable

from src.provenance_pipeline.checks.base import CheckOutcome, CrossDatasetCheck
from src.provenance_pipeline.edf import EdfHeader, compare_size

MAX_EXAMPLES_IN_EVIDENCE = 3


class TruncatedRecordings(CrossDatasetCheck):
    """
    Fails when an .edf or .bdf file is smaller than its header says, because the rest
    of the recording is missing. Warns about files that can't be judged.

    It doesn't compare datasets. It is a cross-dataset check because those run on the
    latest versions only, and headers are only read for those.
    """
    name = "truncated_recordings"
    rule_version = 1

    def __init__(self, load_headers: Callable[[int], list[dict]]):
        self.load_headers = load_headers

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        return {v["id"]: self._judge(self.load_headers(v["id"])) for v in versions}

    def _judge(self, rows: list[dict]) -> CheckOutcome:
        counts: Counter = Counter()
        problems = []
        for row in rows:
            status, evidence = self._judge_recording(row)
            if status != "pass":
                counts[evidence["reason"]] += 1
                problems.append((status, {"recording": row["file_path"], **evidence}))

        if not problems:
            return CheckOutcome("pass", {"recordings": len(rows)})
        # cut-off files first, so the capped examples show them
        problems.sort(key=lambda problem: problem[0] != "fail")
        return CheckOutcome(problems[0][0], {
            "recordings": len(rows),
            "problems": dict(counts),
            "examples": [evidence for _, evidence in problems[:MAX_EXAMPLES_IN_EVIDENCE]],
        })

    @staticmethod
    def _judge_recording(row: dict) -> tuple[str, dict]:
        if row["file_size"] is None:
            return "warning", {"reason": "header not fetched"}
        if row["format_error"] is not None:
            return "warning", {"reason": "unreadable header", "detail": row["format_error"]}
        header = EdfHeader(
            signals=row["signals"], records=row["records"],
            record_bytes=row["record_bytes"], header_bytes=row["header_bytes"],
        )
        return compare_size(header, row["file_size"])
