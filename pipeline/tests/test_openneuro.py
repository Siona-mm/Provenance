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

    results = fetch_eeg_datasets(max_datasets=10)

    assert len(results) == 1
    assert results[0].external_id == "ds000001"
    assert results[0].is_eeg() is True


@respx.mock
def test_fetch_eeg_datasets_stops_at_max_datasets():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json=FAKE_RESPONSE_PAGE)
    )

    results = fetch_eeg_datasets(max_datasets=1)

    assert len(results) == 1


@respx.mock
def test_fetch_eeg_datasets_raises_on_graphql_error():
    respx.post(OPENNEURO_GRAPHQL_URL).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "bad query"}]})
    )

    import pytest
    with pytest.raises(RuntimeError):
        fetch_eeg_datasets(max_datasets=5)