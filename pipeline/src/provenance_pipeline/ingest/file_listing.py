import re
import time
from concurrent.futures import ThreadPoolExecutor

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
# one level only, and the only queries that need ids: a folder's id is its `tree` argument
TOP_LEVEL_QUERY = 'query { snapshot(datasetId: "%s", tag: "%s") { files { id ' + FIELDS + " } } }"
FOLDER_QUERY = (
    'query { snapshot(datasetId: "%s", tag: "%s") { files(tree: "%s", recursive: true) { '
    + FIELDS + " } } }"
)
FOLDER_ID_PATTERN = re.compile(r"[0-9a-f]{40,64}")
FOLDER_WORKERS = 4
RETRY_DELAYS = (2, 5)


class ListingError(Exception):
    """Raised when a file listing can't be fetched completely."""


def with_retries(fetch, sleep=time.sleep, retry_delays=RETRY_DELAYS, retry_on=ListingError):
    """
    Call fetch, retrying `retry_on` errors with a delay between attempts.
    The last one is re-raised. Anything else, such as ValueError (a malformed id),
    is never retried.
    """
    for delay in retry_delays:
        try:
            return fetch()
        except retry_on:
            sleep(delay)
    return fetch()


def request_files(client: httpx.Client, query: str, label: str, is_draft: bool = False) -> list[dict]:
    """The `files` entries of one request. Anything short of a clean answer raises."""
    try:
        response = client.post(OPENNEURO_GRAPHQL_URL, json={"query": query})
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ListingError(f"Failed to fetch file listing for {label}") from exc

    if payload.get("errors"):
        raise ListingError(f"GraphQL errors for {label}: {payload['errors']}")

    data = payload.get("data") or {}
    if is_draft:
        files = ((data.get("dataset") or {}).get("draft") or {}).get("files")
    else:
        files = (data.get("snapshot") or {}).get("files")
    if files is None:
        raise ListingError(f"No file listing returned for {label}")
    return files


def _keep_files(entries: list[dict], folder: str = "") -> list[dict]:
    return [
        {"filename": folder + f["filename"], "size": f["size"], "annexed": f["annexed"]}
        for f in entries
        if not f["directory"]
    ]


def fetch_file_listing(
    client: httpx.Client, dataset_id: str, version_label: str | None = None
) -> list[dict]:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(f"Invalid dataset ID: {dataset_id!r}")
    is_draft = version_label in (None, "draft")
    if not is_draft and not TAG_PATTERN.fullmatch(version_label):
        raise ValueError(f"Invalid version label: {version_label!r}")

    query = DRAFT_QUERY % dataset_id if is_draft else SNAPSHOT_QUERY % (dataset_id, version_label)
    label = f"{dataset_id}@{version_label or 'draft'}"
    return _keep_files(request_files(client, query, label, is_draft))


def fetch_file_listing_by_folder(
    client: httpx.Client,
    dataset_id: str,
    version_label: str,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> list[dict]:
    """
    The same listing, requested one top-level folder at a time. Slower, but it
    returns files that OpenNeuro can leave out of the single recursive request.
    Each request is retried on its own, so one failure doesn't repeat the others.
    """
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(f"Invalid dataset ID: {dataset_id!r}")
    if not TAG_PATTERN.fullmatch(version_label):
        raise ValueError(f"Invalid version label: {version_label!r}")

    label = f"{dataset_id}@{version_label}"

    def request(query: str, name: str) -> list[dict]:
        return with_retries(lambda: request_files(client, query, name), sleep, retry_delays)

    top_level = request(TOP_LEVEL_QUERY % (dataset_id, version_label), label)
    folders = [entry for entry in top_level if entry["directory"]]
    for folder in folders:
        if not FOLDER_ID_PATTERN.fullmatch(folder["id"] or ""):
            raise ListingError(f"Unexpected folder id in {label}: {folder['id']!r}")

    def fetch_folder(folder: dict) -> list[dict]:
        name = folder["filename"]
        query = FOLDER_QUERY % (dataset_id, version_label, folder["id"])
        # names inside a folder are relative to it
        return _keep_files(request(query, f"{label}/{name}"), f"{name}/")

    listing = _keep_files(top_level)
    with ThreadPoolExecutor(max_workers=FOLDER_WORKERS) as executor:
        for files in executor.map(fetch_folder, folders):
            listing.extend(files)
    return listing
