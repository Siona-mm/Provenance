import httpx
import pytest
import respx
import json

from src.provenance_pipeline.ingest.file_listing import ListingError, fetch_file_listing
from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL


def _ok(files):
    return httpx.Response(200, json={"data": {"dataset": {"draft": {"files": files}}}})


def _fetch(dataset_id="ds000001"):
    with httpx.Client() as client:
        return fetch_file_listing(client, dataset_id)


@respx.mock
def test_returns_filename_size_and_annexed():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=_ok([
        {"filename": "README", "size": 10, "directory": False, "annexed": False},
        {"filename": "sub-01/eeg/sub-01_task-rest_eeg.edf", "size": 5000,
         "directory": False, "annexed": True},
    ]))

    assert _fetch() == [
        {"filename": "README", "size": 10, "annexed": False},
        {"filename": "sub-01/eeg/sub-01_task-rest_eeg.edf", "size": 5000, "annexed": True},
    ]


@respx.mock
def test_directory_entries_are_dropped():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=_ok([
        {"filename": "sub-01", "size": 0, "directory": True, "annexed": False},
        {"filename": "README", "size": 10, "directory": False, "annexed": False},
    ]))

    assert [f["filename"] for f in _fetch()] == ["README"]


@respx.mock
def test_empty_listing_is_valid():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=_ok([]))
    assert _fetch() == []


@respx.mock
def test_graphql_error_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "boom"}], "data": None})
    )
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_errors_next_to_partial_data_still_raise():
    payload = {
        "errors": [{"message": "boom"}],
        "data": {"dataset": {"draft": {"files": [
            {"filename": "README", "size": 10, "directory": False, "annexed": False}
        ]}}},
    }
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, json=payload))
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_missing_draft_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"dataset": {"draft": None}}})
    )
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_missing_files_field_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"dataset": {"draft": {"files": None}}}})
    )
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_http_error_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_timeout_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(ListingError):
        _fetch()


@respx.mock
def test_invalid_dataset_id_is_rejected_before_any_request():
    with pytest.raises(ValueError):
        _fetch('ds1"; drop')


def _snapshot_ok(files):
    return httpx.Response(200, json={"data": {"snapshot": {"files": files}}})


@respx.mock
def test_snapshot_listing_uses_the_tag():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=_snapshot_ok([
        {"filename": "README", "size": 1, "directory": False, "annexed": False},
        {"filename": "sub-01", "size": 0, "directory": True, "annexed": False},
    ]))

    with httpx.Client() as client:
        result = fetch_file_listing(client, "ds000001", "2.0.0")

    assert result == [{"filename": "README", "size": 1, "annexed": False}]
    assert 'tag: "2.0.0"' in json.loads(route.calls[0].request.content)["query"]


@respx.mock
def test_draft_label_still_uses_the_draft_query():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=_ok([]))

    with httpx.Client() as client:
        fetch_file_listing(client, "ds000001", "draft")

    assert "draft" in json.loads(route.calls[0].request.content)["query"]


@respx.mock
def test_missing_snapshot_raises_listing_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"snapshot": None}})
    )
    with httpx.Client() as client:
        with pytest.raises(ListingError):
            fetch_file_listing(client, "ds000001", "2.0.0")


@respx.mock
def test_invalid_tag_is_rejected_before_any_request():
    with httpx.Client() as client:
        with pytest.raises(ValueError):
            fetch_file_listing(client, "ds000001", '1"; drop')