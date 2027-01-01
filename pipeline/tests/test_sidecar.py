import httpx
import pytest
import respx

from src.provenance_pipeline.checks.sidecar import SidecarMismatch
from src.provenance_pipeline.ingest.file_listing import ListingError
from src.provenance_pipeline.ingest.recording_header import HeaderFetchError, TemporaryFetchError
from src.provenance_pipeline.ingest.sidecar_sync import fetch_sidecar, sync_eeg_sidecars
from src.provenance_pipeline.storage.postgres_store import (
    get_eeg_sidecars,
    upsert_dataset,
    upsert_dataset_version,
    upsert_file_listing,
)

RECORDING = "sub-01/eeg/sub-01_task-rest_eeg.edf"
SIDECAR = "sub-01/eeg/sub-01_task-rest_eeg.json"


# --- the check ------------------------------------------------------------------


def _header(samples=(500, 500, 500), labels=("Fz", "Cz", "Status"), seconds=1.0) -> dict:
    return {
        "file_path": RECORDING, "record_seconds": seconds,
        "signal_labels": list(labels), "signal_samples": list(samples),
    }


def _run(header, sidecars):
    return SidecarMismatch({1: [header]}.get, {1: sidecars}.get).run_all([{"id": 1}])[1]


@pytest.mark.parametrize("rate", [500, 500.0, "500", 499.9])
def test_the_same_sampling_rate_passes(rate):
    outcome = _run(_header(), {SIDECAR: {"SamplingFrequency": rate, "EEGChannelCount": 2}})
    assert (outcome.status, outcome.evidence) == ("pass", {"recordings": 1, "compared": 1})


def test_the_record_length_is_taken_into_account():
    header = _header(samples=(1000, 1000, 1000), seconds=2.0)
    assert _run(header, {SIDECAR: {"SamplingFrequency": 500}}).status == "pass"


def test_a_different_sampling_rate_fails():
    outcome = _run(_header(), {SIDECAR: {"SamplingFrequency": 512}})

    assert outcome.status == "fail"
    assert outcome.evidence["examples"] == [{
        "recording": RECORDING, "reason": "different sampling rate",
        "described": 512.0, "in_file": 500.0,
    }]


def test_the_rate_of_a_minority_of_the_signals_only_warns():
    header = _header(samples=(500, 500, 1000), labels=("Fz", "Cz", "ECG"))    # as in ds007181
    assert _run(header, {SIDECAR: {"SamplingFrequency": 1000}}).status == "warning"


def test_an_annotation_signal_has_no_sampling_rate():
    header = _header(samples=(500, 500, 57), labels=("Fz", "Cz", "EDF Annotations"))
    assert _run(header, {SIDECAR: {"SamplingFrequency": 57}}).status == "fail"


def test_a_file_with_only_annotations_warns():
    header = _header(samples=(57,), labels=("EDF Annotations",))
    assert _run(header, {SIDECAR: {"SamplingFrequency": 500}}).status == "warning"


def test_more_described_eeg_channels_than_signals_fails():
    outcome = _run(_header(), {SIDECAR: {"SamplingFrequency": 500, "EEGChannelCount": 3}})

    assert outcome.status == "fail"    # the third signal is the status channel
    assert outcome.evidence["examples"][0]["in_file"] == 2


def test_fewer_described_eeg_channels_is_normal():
    sidecar = {"SamplingFrequency": 500, "EEGChannelCount": 1}
    assert _run(_header(), {SIDECAR: sidecar}).status == "pass"


@pytest.mark.parametrize("sidecars", [
    {}, {SIDECAR: None}, {SIDECAR: {}}, {SIDECAR: {"SamplingFrequency": "n/a"}},
])
def test_no_described_sampling_rate_only_warns(sidecars):
    outcome = _run(_header(), sidecars)
    assert outcome.status == "warning"
    assert outcome.evidence["problems"] == {"no sampling rate described": 1}


def test_the_closest_sidecar_wins():
    sidecars = {"task-rest_eeg.json": {"SamplingFrequency": 1}, SIDECAR: {"SamplingFrequency": 500}}
    assert _run(_header(), sidecars).status == "pass"


def test_a_recording_without_a_header_is_not_compared():
    header = {"file_path": RECORDING, "record_seconds": None, "signal_labels": None, "signal_samples": None}
    outcome = _run(header, {})
    assert (outcome.status, outcome.evidence) == ("pass", {"recordings": 1, "compared": 0})


# --- fetching and storing -------------------------------------------------------

URL = "https://files.example/eeg.json"


@respx.mock
@pytest.mark.parametrize("body, expected", [
    (b'{"SamplingFrequency": 500}', {"SamplingFrequency": 500}),
    (b'\xef\xbb\xbf{"a": 1}', {"a": 1}),
    (b'{"a": NaN}', {"a": "NaN"}),
    (b"[1]", None), (b"not json", None), (b"\xff\xfe", None),
])
def test_a_sidecar_is_a_json_object_or_nothing(body, expected):
    respx.get(URL).mock(return_value=httpx.Response(200, content=body))
    with httpx.Client() as client:
        assert fetch_sidecar(client, URL) == expected


@respx.mock
@pytest.mark.parametrize("status, error", [(503, TemporaryFetchError), (403, HeaderFetchError)])
def test_a_failed_sidecar_request_raises(status, error):
    respx.get(URL).mock(return_value=httpx.Response(status))
    with httpx.Client() as client:
        with pytest.raises(error):
            fetch_sidecar(client, URL)


def _version(db_conn, cleanup_dataset, external_id):
    cleanup_dataset(external_id)
    dataset_id = upsert_dataset(db_conn, external_id, "Sidecar test")
    version_id, _ = upsert_dataset_version(db_conn, dataset_id, "1.0.0", {"name": "x"})
    names = [RECORDING, SIDECAR, "task-rest_eeg.json", "task-other_eeg.json"]
    upsert_file_listing(
        db_conn, version_id, [{"filename": n, "size": 9, "annexed": False} for n in names]
    )
    return {"id": version_id, "external_id": external_id, "version_label": "1.0.0"}


def _sync(db_conn, version, fetch, fetch_urls=lambda *args: {SIDECAR: "a", "task-rest_eeg.json": "b"}):
    return sync_eeg_sidecars(
        db_conn, None, [version], fetch_urls=fetch_urls, fetch=fetch, sleep=lambda seconds: None,
    )


def test_only_sidecars_of_recordings_are_stored_and_only_once(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sidecar-store")
    fetch = lambda client, url: {"from": url} if url == "a" else None

    assert _sync(db_conn, version, fetch).stored == 2
    assert _sync(db_conn, version, fetch).stored == 0
    assert get_eeg_sidecars(db_conn, version["id"]) == {
        SIDECAR: {"from": "a"}, "task-rest_eeg.json": None,
    }


def test_failed_sidecars_are_reported_and_tried_again(db_conn, cleanup_dataset):
    version = _version(db_conn, cleanup_dataset, "test-ds-sidecar-fail")

    def fetch(client, url):
        raise HeaderFetchError("HTTP 403")

    def no_links(*args):
        raise ListingError("boom")

    assert _sync(db_conn, version, fetch).not_fetched == {("test-ds-sidecar-fail", "HTTP 403"): 2}
    assert _sync(db_conn, version, fetch, no_links).not_fetched == {
        ("test-ds-sidecar-fail", "no file links"): 2,
    }
    assert get_eeg_sidecars(db_conn, version["id"]) == {}
