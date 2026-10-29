import httpx
from datetime import datetime, timezone

from src.provenance_pipeline.models.dataset import RawDatasetRecord

OPENNEURO_GRAPHQL_URL = "https://openneuro.org/crn/graphql"

DATASETAS_QUERY = """
    query($cursor: String){
        datasets(first: 50, after: $cursor){
            edges{
                node{
                    id
                    name
                    draft{
                        summary{
                            modalities
                            totalFiles
                            tasks
                            size
                        }
                    }
                    analytics{
                        views
                        downloads
                    }
                }
            }
            pageInfo{
                hasNextPage
                endCursor
            }
        }
    }
"""


def fetch_eeg_datasets(max_datasets: int = 50) -> list[RawDatasetRecord]:
    results: list[RawDatasetRecord] = []
    cursor = None

    with httpx.Client(timeout=30.0) as client:
        while len(results) < max_datasets:
            response = client.post(
                OPENNEURO_GRAPHQL_URL,
                json={"query": DATASETAS_QUERY, "variables": {"cursor": cursor}},
            )
            response.raise_for_status()
            payload = response.json()

            if "errors" in payload:
                raise RuntimeError(f"Openneuro GraphQL error: {payload['errors']}")

            page = payload["data"]["datasets"]
            fetched_at = datetime.now(timezone.utc)

            for edge in page["edges"]:
                node = edge["node"]
                record = RawDatasetRecord(
                    external_id=node["id"],
                    name=node.get("name"),
                    summary=(node.get("draft") or {}).get("summary"),
                    analytics=node.get("analytics"),
                    fetched_at=fetched_at,
                )
                if record.is_eeg():
                    results.append(record)
                    if len(results) >= max_datasets:
                        break

                if not page["pageInfo"]["hasNextPage"]:
                    break

                cursor = page["pageInfo"]["endCursor"]


    return results