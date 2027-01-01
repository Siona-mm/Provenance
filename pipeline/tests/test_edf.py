import httpx
import pytest
import respx

from run_truncation_sample import pick_recordings
from src.provenance_pipeline.edf import HeaderFormatError, compare_size, parse_header
from src.provenance_pipeline.ingest.recording_header import (
    OPENNEURO_FILES_URL,
    HeaderFetchError,
    fetch_edf_header,
)


def _header(records=10, samples=(100, 100, 20), header_bytes=None) -> bytes:
    """A header laid out as in the EDF specification."""
    signals = len(samples)
    size = 256 + 256 * signals if header_bytes is None else header_bytes
    fixed = (
        "0".ljust(8) + " " * 80 + " " * 80 + "01.01.2701.01.01"
        + str(size).ljust(8) + " " * 44 + str(records).ljust(8) + "1".ljust(8)
        + str(signals).ljust(4)
    )
    per_signal = " " * 216 * signals + "".join(str(s).ljust(8) for s in samples)
    return (fixed + per_signal + " " * 32 * signals).encode("latin-1")


HEADER_BYTES = 256 + 3 * 256


@pytest.mark.parametrize("extension, sample_bytes", [("edf", 2), ("bdf", 3)])
def test_the_expected_size_follows_from_the_header(extension, sample_bytes):
    header = parse_header(_header(), extension)

    assert header.signals == 3
    assert header.expected_size == HEADER_BYTES + 10 * 220 * sample_bytes


@pytest.mark.parametrize("difference, status", [(0, "pass"), (-1, "fail"), (1, "warning")])
def test_the_size_decides_the_status(difference, status):
    header = parse_header(_header(), "edf")
    assert compare_size(header, header.expected_size + difference)[0] == status


def test_a_cut_off_file_reports_how_much_is_left():
    status, evidence = compare_size(parse_header(_header(), "edf"), HEADER_BYTES + 4 * 440)

    assert status == "fail"
    assert evidence["records_in_header"] == 10
    assert evidence["records_in_file"] == 4


def test_an_unknown_record_count_only_warns():
    status, evidence = compare_size(parse_header(_header(records=-1), "edf"), 5000)

    assert status == "warning"
    assert evidence["expected_size"] is None


@pytest.mark.parametrize("data", [
    b"", b"not an edf file".ljust(300), _header()[:600], _header(header_bytes=512),
])
def test_bytes_that_are_not_a_header_are_rejected(data):
    with pytest.raises(HeaderFormatError):
        parse_header(data, "edf")


PATH = "sub-01/eeg/sub-01_task-rest_eeg.edf"
URL = f"{OPENNEURO_FILES_URL}/ds000001/{PATH}"


def _fetch(listed_size):
    with httpx.Client() as client:
        return fetch_edf_header(client, "ds000001", PATH, listed_size)


@respx.mock
def test_only_the_header_is_requested():
    def respond(request):
        last = int(request.headers["Range"].rpartition("-")[2])
        return httpx.Response(
            206, content=_header()[:last + 1],
            headers={"Content-Range": f"bytes 0-{last}/5424"},
        )

    route = respx.get(URL).mock(side_effect=respond)

    assert _fetch(5424).expected_size == 5424
    assert [c.request.headers["Range"] for c in route.calls] == [
        "bytes=0-255", f"bytes=0-{HEADER_BYTES - 1}",
    ]


@respx.mock
@pytest.mark.parametrize("response", [
    httpx.Response(200, content=b"the whole file"),
    httpx.Response(206, headers={"Content-Range": "bytes 0-255/9999"}),    # another version
    httpx.Response(404),
])
def test_an_answer_that_cannot_be_trusted_is_an_error(response):
    respx.get(URL).mock(return_value=response)
    with pytest.raises(HeaderFetchError):
        _fetch(5424)


def test_the_smallest_recording_of_each_format_is_picked():
    listing = [
        {"filename": f"sub-0{i}/eeg/sub-0{i}_task-rest_eeg.{ext}", "size": 9 - i, "annexed": True}
        for i in (1, 3, 2) for ext in ("edf", "bdf", "set")
    ]
    assert pick_recordings(listing) == [
        ("sub-03/eeg/sub-03_task-rest_eeg.edf", 6),
        ("sub-03/eeg/sub-03_task-rest_eeg.bdf", 6),
    ]
