import httpx
from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.provenance_pipeline.models.dataset import RawDatasetRecord

OPENNEURO_GRAPHQL_URL = "https://openneuro.org/crn/graphql"

DATASETAS_QUERY = """
    query($cursor: String){
        datasets(first: 500, after: $cursor){
            edges{
                node{
                    id
                    name
                    snapshots{
                        tag
                        created
                    }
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


@dataclass
class FetchResult:
    records: list[RawDatasetRecord] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)


def latest_snapshot(snapshots: list[dict] | None) -> dict | None:
    """The snapshot created last, or None if the dataset has no snapshots."""
    valid = [s for s in (snapshots or []) if s and s.get("tag")]
    if not valid:
        return None
    return max(valid, key=lambda s: s.get("created") or "")


def failed_edge_indexes(errors: list[dict]) -> dict[int, list[str]] | None:
    """
    Map page position -> error messages, if every error points inside a
    specific dataset. Returns None if any error can't be attributed to one.
    """
    failed: dict[int, list[str]] = {}
    for error in errors:
        path = error.get("path") or []

        if (
            len(path) >= 4
            and path[0] == "datasets"
            and path[1] == "edges"
            and isinstance(path[2], int)
            and path[3] == "node"
        ):
            failed.setdefault(path[2], []).append(error.get("message", ""))
        else:
            return None
    return failed


def fetch_eeg_datasets() -> FetchResult:
    result = FetchResult()
    cursor = None

    with httpx.Client(timeout=120.0) as client:
        while True:
            response = client.post(
                OPENNEURO_GRAPHQL_URL,
                json={"query": DATASETAS_QUERY, "variables": {"cursor": cursor}},
            )
            response.raise_for_status()
            payload = response.json()

            errors = payload.get("errors")
            data = payload.get("data")
            if errors and not (data and data.get("datasets")):
                raise RuntimeError(f"Openneuro GraphQL error: {errors}")

            page = data["datasets"]
            failed = failed_edge_indexes(errors) if errors else {}
            if failed is None:
                raise RuntimeError(f"Openneuro GraphQL error: {errors}")

            fetched_at = datetime.now(timezone.utc)

            for index, edge in enumerate(page["edges"]):
                node = (edge or {}).get("node")
                if index in failed:
                    result.skipped.append({
                        "external_id": (node or {}).get("id"),
                        "errors": failed[index],
                    })
                    continue
                if not node or not node.get("id"):
                    result.skipped.append({
                        "external_id": None,
                        "errors": ["node missing or has no id"],
                    })
                    continue

                snapshots = [s for s in (node.get("snapshots") or []) if s and s.get("tag")]
                for snapshot in snapshots or [None]:
                    record = RawDatasetRecord(
                        external_id=node["id"],
                        name=node.get("name"),
                        summary=(node.get("draft") or {}).get("summary"),
                        analytics=node.get("analytics"),
                        fetched_at=fetched_at,
                        snapshot_tag=snapshot["tag"] if snapshot else None,
                        snapshot_created=snapshot.get("created") if snapshot else None,
                    )
                    if record.is_eeg():
                        result.records.append(record)

            next_cursor = page["pageInfo"]["endCursor"]
            # stop at the last page, and never loop on a cursor that doesn't advance
            if not page["pageInfo"]["hasNextPage"] or next_cursor is None or next_cursor == cursor:
                break
            cursor = next_cursor

    return result
