import pytest
import respx
import httpx

from src.provenance_pipeline.ingest.openneuro import fetch_eeg_datasets, OPENNEURO_GRAPHQL_URL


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

    results = fetch_eeg_datasets(max_datasets=10).records

    assert len(results) == 1
    assert results[0].external_id == "ds000001"
    assert results[0].is_eeg() is True


@respx.mock
def test_fetch_eeg_datasets_stops_at_max_datasets():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=FAKE_RESPONSE_PAGE)
    )

    results = fetch_eeg_datasets(max_datasets=1).records

    assert len(results) == 1


@respx.mock
def test_fetch_eeg_datasets_raises_on_graphql_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "bad query"}]})
    )

    with pytest.raises(RuntimeError):
        fetch_eeg_datasets(max_datasets=5)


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


def _page(edges, errors):
    return {
        "data": {
            "datasets": {
                "edges": edges,
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        },
        "errors": errors,
    }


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

    result = fetch_eeg_datasets(max_datasets=10)

    assert [r.external_id for r in result.records] == ["ds000001"]
    assert len(result.skipped) == 1                    # two errors, one dataset
    assert result.skipped[0]["external_id"] == "ds000099"


@respx.mock
def test_null_node_is_skipped_with_unknown_id():
    errors = [{"message": "node failed", "path": ["datasets", "edges", 1, "node"]}]
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=_page([GOOD_EDGE, {"node": None}], errors))
    )

    result = fetch_eeg_datasets(max_datasets=10)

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
        fetch_eeg_datasets(max_datasets=10)