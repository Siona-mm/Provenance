import json
from datetime import datetime, timezone

import httpx
import pytest
import respx

from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL
from src.provenance_pipeline.ingest.snapshot import SnapshotError, fetch_snapshot_record
from src.provenance_pipeline.models.dataset import RawDatasetRecord

SNAPSHOT_OK = {"data": {"snapshot": {
    "description": {"Name": "Snapshot name"},
    "summary": {"modalities": ["eeg"], "totalFiles": 62638, "tasks": ["ltpFR"], "size": 9583322399138},
    "analytics": {"views": 16558, "downloads": 231},
}}}


def _record(external_id="ds000001", tag="2.0.0"):
    return RawDatasetRecord(
        external_id=external_id,
        name="Bulk name",
        fetched_at=datetime.now(timezone.utc),
        snapshot_tag=tag,
        snapshot_created="2023-06-01T03:35:20.000Z",
    )


def _fetch(record):
    with httpx.Client() as client:
        return fetch_snapshot_record(client, record, sleep=lambda seconds: None)


@respx.mock
def test_record_is_built_from_the_snapshot():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=SNAPSHOT_OK)
    )

    result = _fetch(_record())

    assert result.name == "Snapshot name"
    assert result.summary.total_files == 62638
    assert result.analytics.views == 16558
    assert result.snapshot_tag == "2.0.0"
    assert result.snapshot_created == "2023-06-01T03:35:20.000Z"
    assert 'tag: "2.0.0"' in json.loads(route.calls[0].request.content)["query"]


@respx.mock
def test_bulk_name_is_the_fallback_when_the_description_is_missing():
    payload = {"data": {"snapshot": {**SNAPSHOT_OK["data"]["snapshot"], "description": None}}}
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, json=payload))

    assert _fetch(_record()).name == "Bulk name"


@respx.mock
def test_a_transient_failure_is_retried():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(
        side_effect=[httpx.Response(500), httpx.Response(200, json=SNAPSHOT_OK)]
    )

    assert _fetch(_record()).name == "Snapshot name"
    assert route.call_count == 2


@respx.mock
def test_it_gives_up_after_three_attempts():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(500))

    with pytest.raises(SnapshotError):
        _fetch(_record())
    assert route.call_count == 3


@respx.mock
def test_graphql_errors_raise_snapshot_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "boom"}], "data": None})
    )
    with pytest.raises(SnapshotError):
        _fetch(_record())


@respx.mock
def test_missing_snapshot_raises_snapshot_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"data": {"snapshot": None}})
    )
    with pytest.raises(SnapshotError):
        _fetch(_record())


@respx.mock
def test_non_json_response_raises_snapshot_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, text="<html>"))
    with pytest.raises(SnapshotError):
        _fetch(_record())


@respx.mock
def test_invalid_tag_or_id_is_rejected_before_any_request():
    with pytest.raises(ValueError):
        _fetch(_record(tag='1"; drop'))
    with pytest.raises(ValueError):
        _fetch(_record(external_id="not-an-id"))