"""
EDF and BDF headers. The header says how many data records follow and how many
samples each one holds, so it also says how large the whole file should be.
"""
from dataclasses import dataclass, field

FIXED_HEADER_BYTES = 256
SIGNAL_HEADER_BYTES = 256     # per signal
SAMPLES_FIELD_OFFSET = 216    # bytes per signal before the "samples per record" field
SAMPLE_BYTES = {"edf": 2, "bdf": 3}


class HeaderFormatError(Exception):
    """Raised when the bytes are not a readable EDF or BDF header."""


@dataclass
class EdfHeader:
    signals: int
    records: int            # -1 when the recorder never filled it in
    record_bytes: int
    header_bytes: int
    record_seconds: float | None = None    # None when the header has no usable value
    signal_labels: list[str] = field(default_factory=list)
    signal_samples: list[int] = field(default_factory=list)    # per record

    @property
    def expected_size(self) -> int | None:
        if self.records < 0:
            return None
        return self.header_bytes + self.records * self.record_bytes


def _number(data: bytes, start: int, length: int, field: str) -> int:
    text = data[start:start + length].decode("latin-1").strip(" \0")
    try:
        return int(text)
    except ValueError:
        raise HeaderFormatError(f"{field} is not a number: {text!r}") from None


def header_size(fixed_header: bytes) -> int:
    """Size of the whole header, from its first 256 bytes."""
    if len(fixed_header) < FIXED_HEADER_BYTES:
        raise HeaderFormatError(f"only {len(fixed_header)} bytes, the header needs 256")
    signals = _number(fixed_header, 252, 4, "number of signals")
    if signals < 1:
        raise HeaderFormatError(f"number of signals is {signals}")
    return FIXED_HEADER_BYTES + signals * SIGNAL_HEADER_BYTES


def parse_header(data: bytes, extension: str) -> EdfHeader:
    size = header_size(data)
    if len(data) < size:
        raise HeaderFormatError(f"only {len(data)} bytes, the header needs {size}")
    declared = _number(data, 184, 8, "header size")
    if declared != size:
        raise HeaderFormatError(f"header size is {declared}, its signals need {size}")

    signals = (size - FIXED_HEADER_BYTES) // SIGNAL_HEADER_BYTES
    first = FIXED_HEADER_BYTES + signals * SAMPLES_FIELD_OFFSET
    samples = [
        _number(data, first + i * 8, 8, "samples per record") for i in range(signals)
    ]
    labels = [
        data[start:start + 16].decode("latin-1").replace("\0", " ").strip()
        for start in range(FIXED_HEADER_BYTES, FIXED_HEADER_BYTES + signals * 16, 16)
    ]
    try:
        seconds = float(data[244:252].decode("latin-1").strip(" \0"))
    except ValueError:
        seconds = 0
    return EdfHeader(
        signals=signals,
        records=_number(data, 236, 8, "number of records"),
        record_bytes=sum(samples) * SAMPLE_BYTES[extension],
        header_bytes=size,
        record_seconds=seconds if 0 < seconds < float("inf") else None,
        signal_labels=labels,
        signal_samples=samples,
    )


def compare_size(header: EdfHeader, actual_size: int) -> tuple[str, dict]:
    """
    (status, evidence). A file smaller than its header promises is cut off. A larger
    one, or one whose header has no record count, can't be judged, so those warn.
    """
    expected = header.expected_size
    evidence = {"actual_size": actual_size, "expected_size": expected}
    if expected is None:
        return "warning", {**evidence, "reason": "no record count in the header"}
    if actual_size == expected:
        return "pass", evidence

    evidence["records_in_header"] = header.records
    if header.record_bytes:
        evidence["records_in_file"] = round(
            (actual_size - header.header_bytes) / header.record_bytes, 2
        )
    if actual_size < expected:
        return "fail", {**evidence, "reason": "smaller than the header says"}
    return "warning", {**evidence, "reason": "larger than the header says"}
