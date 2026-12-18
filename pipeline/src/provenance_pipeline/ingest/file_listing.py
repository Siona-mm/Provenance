import re

import httpx

from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL

DATASET_ID_PATTERN = re.compile(r"ds\d+")
TAG_PATTERN = re.compile(r"[A-Za-z0-9._+-]+")
FIELDS = "filename size directory annexed"
DRAFT_QUERY = (
    'query { dataset(id: "%s") { draft { files(recursive: true) { ' + FIELDS + " } } } }"
)
SNAPSHOT_QUERY = (
    'query { snapshot(datasetId: "%s", tag: "%s") { files(recursive: true) { '
    + FIELDS + " } } }"
)


class ListingError(Exception):
    """Raised when a file listing can't be fetched completely."""


def fetch_file_listing(
    client: httpx.Client, dataset_id: str, version_label: str | None = None
) -> list[dict]:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(f"Invalid dataset ID: {dataset_id!r}")
    is_draft = version_label in (None, "draft")
    if not is_draft and not TAG_PATTERN.fullmatch(version_label):
        raise ValueError(f"Invalid version label: {version_label!r}")

    query = DRAFT_QUERY % dataset_id if is_draft else SNAPSHOT_QUERY % (dataset_id, version_label)

    try:
        response = client.post(OPENNEURO_GRAPHQL_URL, json={"query": query})
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ListingError(f"Failed to fetch file listing for {dataset_id}") from exc

    if payload.get("errors"):
        raise ListingError(f"GraphQL errors for {dataset_id}: {payload['errors']}")

    data = payload.get("data") or {}
    if is_draft:
        files = ((data.get("dataset") or {}).get("draft") or {}).get("files")
    else:
        files = (data.get("snapshot") or {}).get("files")
    if files is None:
        raise ListingError(f"No file listing returned for {dataset_id}@{version_label or 'draft'}")

    return [
        {"filename": f["filename"], "size": f["size"], "annexed": f["annexed"]}
        for f in files
        if not f["directory"]
    ]