import time

import httpx

from src.provenance_pipeline.edf import (
    FIXED_HEADER_BYTES,
    SIGNAL_HEADER_BYTES,
    EdfHeader,
    header_size,
    parse_header,
)
from src.provenance_pipeline.ingest.file_listing import (
    DATASET_ID_PATTERN,
    RETRY_DELAYS,
    TAG_PATTERN,
    request_files,
    with_retries,
)

URLS_QUERY = (
    'query { snapshot(datasetId: "%s", tag: "%s") { '
    "files(recursive: true) { filename urls } } }"
)
# enough for 64 signals, so most headers need one request
FIRST_READ_BYTES = FIXED_HEADER_BYTES + 64 * SIGNAL_HEADER_BYTES


class HeaderFetchError(Exception):
    """Raised when a header can't be fetched, or belongs to a different file."""


class TemporaryFetchError(HeaderFetchError):
    """A failure that may go away, so it is worth another try."""


def fetch_file_urls(client: httpx.Client, dataset_id: str, version_label: str) -> dict[str, str]:
    """
    path -> link to the file exactly as it is in this version. The plain path in
    OpenNeuro's bucket serves the newest file instead, or nothing if it was removed.
    """
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(f"Invalid dataset ID: {dataset_id!r}")
    if not TAG_PATTERN.fullmatch(version_label):
        raise ValueError(f"Invalid version label: {version_label!r}")
    query = URLS_QUERY % (dataset_id, version_label)
    files = request_files(client, query, f"{dataset_id}@{version_label}")
    return {f["filename"]: f["urls"][0] for f in files if f["urls"]}


def _read_start(client: httpx.Client, url: str, length: int, listed_size: int) -> bytes:
    """The first `length` bytes of a file, or all of a shorter one."""
    headers = {"Range": f"bytes=0-{length - 1}"}
    try:
        with client.stream("GET", url, headers=headers, follow_redirects=True) as response:
            if response.status_code >= 500 or response.status_code == 429:
                raise TemporaryFetchError(f"HTTP {response.status_code}")
            if response.status_code not in (200, 206):
                raise HeaderFetchError(f"HTTP {response.status_code}")

            if response.status_code == 206:
                size = response.headers.get("Content-Range", "").rpartition("/")[2]
            else:
                size = response.headers.get("Content-Length", "")
            if size.isdigit() and int(size) != listed_size:
                raise HeaderFetchError(f"the file has {size} bytes, the listing says {listed_size}")

            if response.status_code == 206:
                return response.read()    # read to the end, so the connection is reused

            # the server ignored Range and is sending everything, so stop once there
            # is enough. Leaving the block closes the connection.
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) >= length:
                    break
            return data[:length]
    except httpx.HTTPError as exc:
        raise TemporaryFetchError(f"{type(exc).__name__}: {exc}") from exc


def fetch_edf_header(
    client: httpx.Client,
    url: str,
    extension: str,
    listed_size: int,
    sleep=time.sleep,
    retry_delays=RETRY_DELAYS,
) -> EdfHeader:
    def read(length: int) -> bytes:
        return with_retries(
            lambda: _read_start(client, url, length, listed_size),
            sleep, retry_delays, retry_on=TemporaryFetchError,
        )

    data = read(FIRST_READ_BYTES)
    needed = header_size(data)
    if needed > len(data):
        data = read(needed)
    return parse_header(data, extension)
