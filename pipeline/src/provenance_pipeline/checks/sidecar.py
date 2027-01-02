from collections import Counter
from typing import Callable

from src.provenance_pipeline.bids import find_sidecars
from src.provenance_pipeline.checks.base import CheckOutcome, CrossDatasetCheck

MAX_EXAMPLES_IN_EVIDENCE = 3
RATE_TOLERANCE = 0.01    # 1%: allows for rounding, and 250 against 256 Hz still differs


def _number(value) -> float | None:
    """A positive number, also when it was written as text. Anything else is None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 0 < number < float("inf") else None


def _same_rate(a: float, b: float) -> bool:
    return abs(a - b) <= RATE_TOLERANCE * b


def compare_with_sidecar(header: dict, sidecar: dict) -> tuple[str, dict]:
    """(status, evidence) for one recording's header and its merged _eeg.json."""
    data_signals = [
        (label, samples / header["record_seconds"])
        for label, samples in zip(header["signal_labels"], header["signal_samples"])
        if "annotations" not in label.lower()
    ]
    if not data_signals:
        return "warning", {"reason": "the file has only annotations"}
    rates = Counter(round(rate, 3) for _, rate in data_signals)
    main_rate = rates.most_common(1)[0][0]

    # Extra signals are normal, because recorders also save unused inputs and a status
    # channel. Fewer signals than the described EEG channels can't be right.
    described_eeg = _number(sidecar.get("EEGChannelCount"))
    available = sum(label.lower() != "status" for label, _ in data_signals)
    if described_eeg is not None and described_eeg > available:
        return "fail", {
            "reason": "more EEG channels described than the file has",
            "described": described_eeg, "in_file": available,
        }

    described_rate = _number(sidecar.get("SamplingFrequency"))
    if described_rate is None:
        return "warning", {"reason": "no sampling rate described", "in_file": main_rate}
    evidence = {"described": described_rate, "in_file": main_rate}
    if _same_rate(described_rate, main_rate):
        return "pass", evidence
    if any(_same_rate(described_rate, rate) for rate in rates):
        return "warning", {"reason": "sampling rate of a minority of the signals", **evidence}
    return "fail", {"reason": "different sampling rate", **evidence}


class SidecarMismatch(CrossDatasetCheck):
    """
    Compares what an .edf or .bdf header says with the _eeg.json that describes it.
    A cross-dataset check for the same reason as truncated_recordings: headers are
    only stored for latest versions.

    Recordings without a usable header are left to truncated_recordings, which reports
    them, and only lower the `compared` count here.
    """
    name = "sidecar_mismatch"
    rule_version = 1

    def __init__(
        self,
        load_headers: Callable[[int], list[dict]],
        load_sidecars: Callable[[int], dict[str, dict | None]],
    ):
        self.load_headers = load_headers
        self.load_sidecars = load_sidecars

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        return {
            v["id"]: self._judge(self.load_headers(v["id"]), self.load_sidecars(v["id"]))
            for v in versions
        }

    @staticmethod
    def _judge(headers: list[dict], sidecars: dict[str, dict | None]) -> CheckOutcome:
        usable = [h for h in headers if h["signal_samples"] and h["record_seconds"]]
        applies = find_sidecars([h["file_path"] for h in usable], sidecars)

        counts: Counter = Counter()
        problems = []
        for header in usable:
            path = header["file_path"]
            merged: dict = {}
            for sidecar_path in applies[path]:
                merged.update(sidecars[sidecar_path] or {})
            status, evidence = compare_with_sidecar(header, merged)
            if status != "pass":
                counts[evidence["reason"]] += 1
                problems.append((status, {"recording": path, **evidence}))

        evidence = {"recordings": len(headers), "compared": len(usable)}
        if not problems:
            return CheckOutcome("pass", evidence)
        problems.sort(key=lambda problem: problem[0] != "fail")
        return CheckOutcome(problems[0][0], {
            **evidence,
            "problems": dict(counts),
            "examples": [example for _, example in problems[:MAX_EXAMPLES_IN_EVIDENCE]],
        })
