import json

import httpx
import pytest
import respx

from src.provenance_pipeline.edf import HeaderFormatError, compare_size, parse_header
from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL
from src.provenance_pipeline.ingest.recording_header import (
    FIRST_READ_BYTES,
    HeaderFetchError,
    fetch_edf_header,
    fetch_file_urls,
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
    labels = "".join(name.ljust(16) for name in ("Fz", "Cz", "EDF Annotations"))
    per_signal = labels[:16 * signals].ljust(216 * signals) + "".join(str(s).ljust(8) for s in samples)
    return (fixed + per_signal + " " * 32 * signals).encode("latin-1")


HEADER_BYTES = 256 + 3 * 256


@pytest.mark.parametrize("extension, sample_bytes", [("edf", 2), ("bdf", 3)])
def test_the_expected_size_follows_from_the_header(extension, sample_bytes):
    header = parse_header(_header(), extension)

    assert header.signals == 3
    assert header.signal_samples == [100, 100, 20]
    assert header.signal_labels == ["Fz", "Cz", "EDF Annotations"]
    assert header.record_seconds == 1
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
URL = "https://files.example/sub-01_task-rest_eeg.edf?versionId=abc"


def _fetch(listed_size, delays=None):
    with httpx.Client() as client:
        return fetch_edf_header(
            client, URL, "edf", listed_size, sleep=(delays if delays is not None else []).append
        )


def _serve(content: bytes, total: int):
    """Answer range requests like OpenNeuro's storage does."""
    def respond(request):
        last = int(request.headers["Range"].rpartition("-")[2])
        return httpx.Response(
            206, content=content[:last + 1],
            headers={"Content-Range": f"bytes 0-{last}/{total}"},
        )
    return respx.get(URL).mock(side_effect=respond)


@respx.mock
def test_a_small_header_needs_one_request():
    route = _serve(_header().ljust(50000), total=90000)

    assert _fetch(90000).expected_size == HEADER_BYTES + 10 * 440
    assert [c.request.headers["Range"] for c in route.calls] == [f"bytes=0-{FIRST_READ_BYTES - 1}"]


@respx.mock
def test_a_header_with_many_signals_is_read_in_full():
    route = _serve(_header(samples=(100,) * 128).ljust(90000), total=90000)

    assert _fetch(90000).signals == 128
    assert route.calls[1].request.headers["Range"] == f"bytes=0-{256 * 129 - 1}"


@respx.mock
def test_a_server_that_ignores_range_still_works():
    respx.get(URL).mock(return_value=httpx.Response(200, content=_header().ljust(50000)))
    assert _fetch(50000).signals == 3


@respx.mock
@pytest.mark.parametrize("response", [
    httpx.Response(206, headers={"Content-Range": "bytes 0-255/9999"}),    # another file
    httpx.Response(403),
])
def test_a_lasting_failure_is_not_retried(response):
    route = respx.get(URL).mock(return_value=response)
    with pytest.raises(HeaderFetchError):
        _fetch(5424)
    assert route.call_count == 1


@respx.mock
def test_a_temporary_failure_is_retried():
    good = httpx.Response(
        206, content=_header(), headers={"Content-Range": "bytes 0-99/5424"}
    )
    respx.get(URL).mock(side_effect=[httpx.Response(503), httpx.ConnectTimeout("slow"), good])
    delays = []

    assert _fetch(5424, delays).signals == 3
    assert delays == [2, 5]


@respx.mock
def test_file_urls_are_taken_from_the_requested_version():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, json={
        "data": {"snapshot": {"files": [
            {"filename": "a_eeg.edf", "urls": [URL]}, {"filename": "sub-01", "urls": []},
        ]}}
    }))
    with httpx.Client() as client:
        assert fetch_file_urls(client, "ds000001", "1.0.0") == {"a_eeg.edf": URL}
    assert 'tag: "1.0.0"' in json.loads(route.calls[0].request.content)["query"]
