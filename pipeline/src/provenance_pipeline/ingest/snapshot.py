import re
import time

import httpx

from src.provenance_pipeline.ingest.openneuro import OPENNEURO_GRAPHQL_URL
from src.provenance_pipeline.models.dataset import RawDatasetRecord

DATASET_ID_PATTERN = re.compile(r"ds\d+")
TAG_PATTERN = re.compile(r"[A-Za-z0-9._+-]+")
RETRY_DELAYS = (2, 5)

SNAPSHOT_QUERY = (
    'query { snapshot(datasetId: "%s", tag: "%s") { '
    "description { Name } "
    "summary { modalities totalFiles tasks size } "
    "analytics { views downloads } } }"
)


class SnapshotError(Exception):
    """Raised when a snapshot's metadata can't be fetched completely."""


def _request_snapshot(client: httpx.Client, dataset_id: str, tag: str) -> dict:
    try:
        response = client.post(
            OPENNEURO_GRAPHQL_URL, json={"query": SNAPSHOT_QUERY % (dataset_id, tag)}
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SnapshotError(f"Failed to fetch snapshot {dataset_id}@{tag}") from exc

    if payload.get("errors"):
        raise SnapshotError(f"GraphQL errors for {dataset_id}@{tag}: {payload['errors']}")

    snapshot = (payload.get("data") or {}).get("snapshot")
    if not snapshot:
        raise SnapshotError(f"No snapshot returned for {dataset_id}@{tag}")
    return snapshot


def fetch_snapshot_record(
    client: httpx.Client,
    record: RawDatasetRecord,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> RawDatasetRecord:
    """The record for the dataset's latest snapshot, with metadata read from that snapshot."""
    if not DATASET_ID_PATTERN.fullmatch(record.external_id):
        raise ValueError(f"Invalid dataset ID: {record.external_id!r}")
    tag = record.snapshot_tag
    if not tag or not TAG_PATTERN.fullmatch(tag):
        raise ValueError(f"Invalid snapshot tag: {tag!r}")

    for attempt in range(len(retry_delays) + 1):
        try:
            snapshot = _request_snapshot(client, record.external_id, tag)
            break
        except SnapshotError:
            if attempt == len(retry_delays):
                raise
            sleep(retry_delays[attempt])

    return RawDatasetRecord(
        external_id=record.external_id,
        name=(snapshot.get("description") or {}).get("Name") or record.name,
        summary=snapshot.get("summary"),
        analytics=snapshot.get("analytics"),
        fetched_at=record.fetched_at,
        snapshot_tag=tag,
        snapshot_created=record.snapshot_created,
    )