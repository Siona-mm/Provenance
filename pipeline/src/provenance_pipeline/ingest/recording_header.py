from urllib.parse import quote

import httpx

from src.provenance_pipeline.edf import FIXED_HEADER_BYTES, EdfHeader, header_size, parse_header

# OpenNeuro's public bucket. It serves the current file at each path, which can be
# newer than a stored version, so the size is compared with the listing first.
OPENNEURO_FILES_URL = "https://s3.amazonaws.com/openneuro.org"


class HeaderFetchError(Exception):
    """Raised when a header can't be fetched, or belongs to a different file version."""


def _read_start(client: httpx.Client, url: str, length: int, listed_size: int) -> bytes:
    """The first `length` bytes of a file, without downloading the rest."""
    try:
        with client.stream("GET", url, headers={"Range": f"bytes=0-{length - 1}"}) as response:
            response.raise_for_status()
            # a server that ignores Range would send the whole recording
            if response.status_code != 206:
                raise HeaderFetchError(f"no partial answer for {url}")
            stored_size = response.headers.get("Content-Range", "").rpartition("/")[2]
            if stored_size != str(listed_size):
                raise HeaderFetchError(
                    f"{url} has {stored_size} bytes, the listing says {listed_size}"
                )
            return response.read()
    except httpx.HTTPError as exc:
        raise HeaderFetchError(f"Failed to read {url}: {exc}") from exc


def fetch_edf_header(
    client: httpx.Client, dataset_id: str, file_path: str, listed_size: int
) -> EdfHeader:
    url = f"{OPENNEURO_FILES_URL}/{dataset_id}/{quote(file_path)}"
    fixed = _read_start(client, url, FIXED_HEADER_BYTES, listed_size)
    data = _read_start(client, url, header_size(fixed), listed_size)
    return parse_header(data, file_path.rpartition(".")[2])
