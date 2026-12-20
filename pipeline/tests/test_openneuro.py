import json

import pytest
import respx
import httpx

from src.provenance_pipeline.ingest.openneuro import fetch_eeg_datasets, latest_snapshot, OPENNEURO_GRAPHQL_URL


FAKE_RESPONSE_PAGE = {
    "data": {
        "datasets": {
            "edges": [
                {
                    "node": {
                        "id": "ds000001",
                        "name": "Fake EEG dataset",
                        "draft": {
                            "summary": {
                                "modalities": ["EEG"],
                                "totalFiles": 10,
                                "tasks": ["rest"],
                                "size": 1000,
                            }
                        },
                        "analytics": {"views": 5, "downloads": 1},
                    }
                },
                {
                    "node": {
                        "id": "ds000002",
                        "name": "Fake MRI dataset",
                        "draft": {
                            "summary": {
                                "modalities": ["MRI"],
                                "totalFiles": 20,
                                "tasks": [],
                                "size": 2000,
                            }
                        },
                        "analytics": None,
                    }
                },
            ],
            "pageInfo": {"hasNextPage": False, "endCursor": None},
        }
    }
}


@respx.mock
def test_fetch_eeg_datasets_filters_non_eeg():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=FAKE_RESPONSE_PAGE)
    )

    results = fetch_eeg_datasets().records

    assert len(results) == 1
    assert results[0].external_id == "ds000001"
    assert results[0].is_eeg() is True


@respx.mock
def test_fetch_eeg_datasets_raises_on_graphql_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "bad query"}]})
    )

    with pytest.raises(RuntimeError):
        fetch_eeg_datasets()


GOOD_EDGE = {
    "node": {
        "id": "ds000001",
        "name": "Good EEG dataset",
        "draft": {
            "summary": {
                "modalities": ["eeg"],
                "totalFiles": 10,
                "tasks": ["rest"],
                "size": 1000,
            }
        },
        "analytics": {"views": 5, "downloads": 1},
    }
}


def _page(edges, errors=None, has_next=False, end_cursor=None):
    return {
        "data": {
            "datasets": {
                "edges": edges,
                "pageInfo": {"hasNextPage": has_next, "endCursor": end_cursor},
            }
        },
        "errors": errors,
    }


def _edge(dataset_id, modality="eeg"):
    return {
        "node": {
            "id": dataset_id,
            "name": f"Dataset {dataset_id}",
            "draft": {
                "summary": {
                    "modalities": [modality],
                    "totalFiles": 1,
                    "tasks": ["rest"],
                    "size": 10,
                }
            },
            "analytics": None,
        }
    }


@respx.mock
def test_fetch_follows_cursor_across_pages():
    route = respx.post(OPENNEURO_GRAPHQL_URL).mock(
        side_effect=[
            httpx.Response(
                200, json=_page([_edge("ds000001")], has_next=True, end_cursor="cursor-1")
            ),
            httpx.Response(200, json=_page([_edge("ds000002"), _edge("ds000003", "mri")])),
        ]
    )

    result = fetch_eeg_datasets()

    assert [r.external_id for r in result.records] == ["ds000001", "ds000002"]
    assert route.call_count == 2
    first_request = json.loads(route.calls[0].request.content)
    second_request = json.loads(route.calls[1].request.content)
    assert first_request["variables"]["cursor"] is None
    assert second_request["variables"]["cursor"] == "cursor-1"


@respx.mock
def test_failed_dataset_is_skipped_and_reported_not_fatal():
    broken_edge = {"node": {"id": "ds000099", "name": None, "draft": None, "analytics": None}}
    errors = [
        {
            "message": 'Failed to fetch snapshots for dataset "ds000099": 404 Not Found',
            "path": ["datasets", "edges", 1, "node", "name"],
        },
        {
            "message": "Unexpected end of JSON input",
            "path": ["datasets", "edges", 1, "node", "draft"],
        },
    ]
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=_page([GOOD_EDGE, broken_edge], errors))
    )

    result = fetch_eeg_datasets()

    assert [r.external_id for r in result.records] == ["ds000001"]
    assert len(result.skipped) == 1                    # two errors, one dataset
    assert result.skipped[0]["external_id"] == "ds000099"


@respx.mock
def test_null_node_is_skipped_with_unknown_id():
    errors = [{"message": "node failed", "path": ["datasets", "edges", 1, "node"]}]
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=_page([GOOD_EDGE, {"node": None}], errors))
    )

    result = fetch_eeg_datasets()

    assert [r.external_id for r in result.records] == ["ds000001"]
    assert len(result.skipped) == 1
    assert result.skipped[0]["external_id"] is None


@respx.mock
def test_error_not_tied_to_a_dataset_still_aborts():
    errors = [{"message": "boom", "path": ["datasets"]}]
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=_page([GOOD_EDGE], errors))
    )

    with pytest.raises(RuntimeError):
        fetch_eeg_datasets()
    
@respx.mock
def test_null_node_without_error_is_reported_not_a_crash():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=_page([GOOD_EDGE, {"node": None}]))
    )

    result = fetch_eeg_datasets()

    assert [r.external_id for r in result.records] == ["ds000001"]
    assert len(result.skipped) == 1

def test_latest_snapshot_is_the_one_created_last():
    snapshots = [
        {"tag": "2.0.0", "created": "2023-06-01T03:35:20.000Z"},
        {"tag": "1.0.0", "created": "2023-01-12T14:43:59.000Z"},
    ]
    assert latest_snapshot(snapshots)["tag"] == "2.0.0"


def test_latest_snapshot_of_nothing_is_none():
    assert latest_snapshot(None) is None
    assert latest_snapshot([]) is None


@respx.mock
def test_fetch_returns_one_record_per_snapshot():
    edge = _edge("ds000001")
    edge["node"]["snapshots"] = [
        {"tag": "1.0.0", "created": "2023-01-12T14:43:59.000Z"},
        {"tag": "1.1.0", "created": "2023-01-15T15:47:42.000Z"},
    ]
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, json=_page([edge])))

    records = fetch_eeg_datasets().records

    assert [(r.snapshot_tag, r.snapshot_created) for r in records] == [
        ("1.0.0", "2023-01-12T14:43:59.000Z"),
        ("1.1.0", "2023-01-15T15:47:42.000Z"),
    ]


@respx.mock
def test_dataset_without_snapshots_gets_one_draft_record():
    edge = _edge("ds000001")
    edge["node"]["snapshots"] = []
    respx.post(OPENNEURO_GRAPHQL_URL).mock(return_value=httpx.Response(200, json=_page([edge])))

    assert [r.snapshot_tag for r in fetch_eeg_datasets().records] == [None]
