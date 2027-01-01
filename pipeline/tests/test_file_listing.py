import httpx
import pytest
import respx
import json

from src.provenance_pipeline.ingest.file_listing import (
    ListingError,
    fetch_file_listing,
    fetch_file_listing_by_folder,
)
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


# --- folder by folder -------------------------------------------------------

SUB_01, CODE = "a" * 40, "b" * 40


def _entry(filename, directory=False, folder_id=None):
    return {"id": folder_id, "filename": filename, "size": 1,
            "directory": directory, "annexed": False}


TOP_LEVEL = [_entry("README"), _entry("sub-01", True, SUB_01), _entry("code", True, CODE)]


def _fetch_by_folder(answers, requested=None, delays=None):
    """
    answers: folder id (or None for the top level) -> httpx.Response, or a list of
    them to give one per request. requested collects the ids in request order.
    """
    def respond(request):
        query = json.loads(request.content)["query"]
        folder_id = next((i for i in answers if i and i in query), None)
        if requested is not None:
            requested.append(folder_id)
        answer = answers[folder_id]
        return answer.pop(0) if isinstance(answer, list) else answer

    respx.post(OPENNEURO_GRAPHQL_URL).mock(side_effect=respond)
    with httpx.Client() as client:
        return fetch_file_listing_by_folder(
            client, "ds000001", "1.0.0",
            sleep=(delays if delays is not None else []).append,
        )


@respx.mock
def test_by_folder_joins_the_folders_and_restores_full_paths():
    result = _fetch_by_folder({
        None: _snapshot_ok(TOP_LEVEL),
        SUB_01: _snapshot_ok([_entry("eeg/sub-01_task-rest_eeg.edf"), _entry("eeg", True)]),
        CODE: _snapshot_ok([_entry("run.m")]),
    })

    assert [f["filename"] for f in result] == [
        "README", "sub-01/eeg/sub-01_task-rest_eeg.edf", "code/run.m",
    ]
    assert result[0] == {"filename": "README", "size": 1, "annexed": False}


@respx.mock
def test_by_folder_raises_if_one_folder_fails():
    with pytest.raises(ListingError):
        _fetch_by_folder({
            None: _snapshot_ok(TOP_LEVEL),
            SUB_01: _snapshot_ok([_entry("eeg/sub-01_task-rest_eeg.edf")]),
            CODE: httpx.Response(500),
        })


@respx.mock
def test_by_folder_rejects_a_folder_id_that_is_not_a_hash():
    with pytest.raises(ListingError):
        _fetch_by_folder({None: _snapshot_ok([_entry("sub-01", True, 'x"; drop')])})


def test_by_folder_rejects_an_invalid_tag_before_any_request():
    with httpx.Client() as client:
        with pytest.raises(ValueError):
            fetch_file_listing_by_folder(client, "ds000001", '1"; drop')


@respx.mock
def test_by_folder_retries_only_the_folder_that_failed():
    requested, delays = [], []

    result = _fetch_by_folder({
        None: _snapshot_ok(TOP_LEVEL),
        SUB_01: [httpx.Response(500), httpx.Response(500), _snapshot_ok([_entry("a.edf")])],
        CODE: _snapshot_ok([_entry("run.m")]),
    }, requested, delays)

    assert [f["filename"] for f in result] == ["README", "sub-01/a.edf", "code/run.m"]
    assert requested.count(None) == 1
    assert requested.count(SUB_01) == 3
    assert requested.count(CODE) == 1
    assert delays == [2, 5]
