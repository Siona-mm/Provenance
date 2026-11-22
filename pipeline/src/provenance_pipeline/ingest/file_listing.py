import re

import httpx

from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL

DATASET_ID_PATTERN = re.compile(r"ds\d+")
FILES_QUERY = (
    'query { dataset(id: "%s") { draft { files(recursive: true) '
    "{ filename size directory annexed } } } }"
)


class ListingError(Exception):
    """Raised when a file listing can't be fetched completely."""


def fetch_file_listing(client: httpx.Client, dataset_id: str) -> list[dict]:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(f"Invalid dataset ID: {dataset_id!r}")

    try:
        response = client.post(
            OPENNEURO_GRAPHQL_URL, json={"query": FILES_QUERY % dataset_id}
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ListingError(f"Failed to fetch file listing for {dataset_id}") from exc

    if payload.get("errors"):
        raise ListingError(f"GraphQL errors for {dataset_id}: {payload['errors']}")

    files = (
        ((payload.get("data") or {}).get("dataset") or {}).get("draft") or {}
    ).get("files")
    if files is None:
        raise ListingError(f"No draft file listing returned for {dataset_id}")

    return [
        {"filename": f["filename"], "size": f["size"], "annexed": f["annexed"]}
        for f in files
        if not f["directory"]
    ]