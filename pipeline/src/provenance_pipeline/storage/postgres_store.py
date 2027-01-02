import psycopg2
import psycopg2.extras
from src.provenance_pipeline.config import DATABASE_URL
from src.provenance_pipeline.bids import Recording
from src.provenance_pipeline.edf import EdfHeader

def get_connection():
    return psycopg2.connect(DATABASE_URL)


def upsert_dataset(conn, external_id: str, name: str | None) -> int:

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO datasets(external_id, name)
            VALUES (%s, %s)
            ON CONFLICT (external_id)
            DO UPDATE SET last_seen_at = now()
            RETURNING id;
            """,
            (external_id, name),
        )
        dataset_id = cur.fetchone()[0]
    conn.commit()
    return dataset_id


def upsert_dataset_version(conn, dataset_id: int, version_label: str, raw_metadata: dict) -> tuple[int, bool]:

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id FROM dataset_versions
            WHERE dataset_id=%s AND version_label=%s;
            """,
            (dataset_id, version_label),
        )
        existing  = cur.fetchone()

        if existing:
            return existing[0], False

        cur.execute(
            """
            INSERT INTO dataset_versions (dataset_id, version_label, raw_metadata)
            VALUES (%s, %s, %s)
            RETURNING id;
            """,
            (dataset_id, version_label,  psycopg2.extras.Json(raw_metadata)),
        )
        version_id = cur.fetchone()[0]

    conn.commit()
    return version_id, True


def create_pipeline_run(conn) -> int:

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (status)
            VALUES ('running')
            RETURNING id;
            """
        )
        run_id = cur.fetchone()[0]
    
    conn.commit()
    return run_id

def mark_pipeline_run_success(conn, run_id: int) -> None:

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'success', finished_at = now()
            WHERE id = %s;
            """,
            (run_id,),
        )
    conn.commit()


def mark_pipeline_run_failed(conn, run_id: int) -> None:

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pipeline_runs
            SET status = 'failed', finished_at = now()
            WHERE id = %s;
            """,
            (run_id,),
        )
    conn.commit()


def get_dataset_versions(conn, latest_only: bool = True) -> list[dict]:
    """Latest version per dataset by default, or every version, oldest first."""
    with conn.cursor() as cur:
        if latest_only:
            cur.execute(
                """
                SELECT DISTINCT ON (dv.dataset_id)
                       dv.id, d.external_id, dv.version_label, dv.raw_metadata
                FROM dataset_versions dv
                JOIN datasets d ON d.id = dv.dataset_id
                ORDER BY dv.dataset_id,
                         dv.raw_metadata->>'snapshot_created' DESC NULLS LAST,
                         dv.id DESC;
                """
            )
        else:
            cur.execute(
                """
                SELECT dv.id, d.external_id, dv.version_label, dv.raw_metadata
                FROM dataset_versions dv
                JOIN datasets d ON d.id = dv.dataset_id
                ORDER BY d.external_id,
                         dv.raw_metadata->>'snapshot_created' ASC NULLS LAST,
                         dv.id;
                """
            )
        rows = cur.fetchall()

    return [
        {"id": r[0], "external_id": r[1], "version_label": r[2], "raw_metadata": r[3]}
        for r in rows
    ]



def get_check_definitions(conn) -> dict[str, dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, name, default_severity, rule_version
            FROM checks;
            """
        )
        rows = cur.fetchall()

    return {
        row[1]: {"id": row[0], "default_severity": row[2], "rule_version": row[3]}
        for row in rows
    }


def upsert_check_result(
        conn,
        check_id: int,
        dataset_version_id: int,
        run_id: int,
        status: str,
        severity: str,
        evidence: dict,
        rule_version: int,
        recording_id: int | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
             """
            INSERT INTO check_results
                (check_id, dataset_version_id, recording_id, run_id,
                 status, severity, evidence, rule_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT ON CONSTRAINT uq_check_results_target
            DO UPDATE SET
                run_id = EXCLUDED.run_id,
                status = EXCLUDED.status,
                severity = EXCLUDED.severity,
                evidence = EXCLUDED.evidence,
                created_at = now();
            """,
            (
                check_id,
                dataset_version_id,
                recording_id,
                run_id,
                status,
                severity,
                psycopg2.extras.Json(evidence),
                rule_version,
            ),
        )

    conn.commit()


def upsert_file_listing(conn, dataset_version_id: int, listing: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dataset_file_listings
                (dataset_version_id, file_count, listing)
            VALUES (%s, %s, %s)
            ON CONFLICT (dataset_version_id)
            DO UPDATE SET
                file_count = EXCLUDED.file_count,
                listing = EXCLUDED.listing,
                fetched_at = now();
            """,
            (dataset_version_id, len(listing), psycopg2.extras.Json(listing)),
        )
    conn.commit()


def _listing_target(row: tuple) -> dict:
    """What the listing sync needs to know about a version."""
    return {
        "id": row[0],
        "external_id": row[1],
        "version_label": row[2],
        "summary_total_files": row[3],
    }


def get_versions_missing_listing(conn, latest_only: bool = True) -> list[dict]:
    """Versions with no stored file listing, newest first within a dataset."""
    with conn.cursor() as cur:
        if latest_only:
            cur.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (dv.dataset_id)
                           dv.id, dv.dataset_id, dv.version_label, dv.raw_metadata
                    FROM dataset_versions dv
                    ORDER BY dv.dataset_id,
                             dv.raw_metadata->>'snapshot_created' DESC NULLS LAST,
                             dv.id DESC
                )
                SELECT l.id, d.external_id, l.version_label,
                       (l.raw_metadata->'summary'->>'total_files')::int
                FROM latest l
                JOIN datasets d ON d.id = l.dataset_id
                LEFT JOIN dataset_file_listings fl ON fl.dataset_version_id = l.id
                WHERE fl.dataset_version_id IS NULL
                ORDER BY d.external_id;
                """
            )
        else:
            cur.execute(
                """
                SELECT dv.id, d.external_id, dv.version_label,
                       (dv.raw_metadata->'summary'->>'total_files')::int
                FROM dataset_versions dv
                JOIN datasets d ON d.id = dv.dataset_id
                LEFT JOIN dataset_file_listings fl ON fl.dataset_version_id = dv.id
                WHERE fl.dataset_version_id IS NULL
                ORDER BY d.external_id,
                         dv.raw_metadata->>'snapshot_created' DESC NULLS LAST;
                """
            )
        rows = cur.fetchall()
    return [_listing_target(row) for row in rows]


def get_known_versions(conn) -> set[tuple[str, str]]:
    """Every stored (external_id, version_label) pair."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.external_id, dv.version_label
            FROM dataset_versions dv
            JOIN datasets d ON d.id = dv.dataset_id;
            """
        )
        return {(row[0], row[1]) for row in cur.fetchall()}

def upsert_recordings(
    conn, dataset_version_id: int, recordings: list[Recording]
) -> tuple[int, int]:
    """
    Make the recordings table match `recordings` for one version.
    Returns (stored, skipped). Recordings without a subject can't be stored
    because recordings.subject_label is NOT NULL, so they are counted instead.
    """
    storable = [r for r in recordings if r.subject_label is not None]
    skipped = len(recordings) - len(storable)

    rows = [
        (dataset_version_id, r.subject_label, r.session_label, r.file_path)
        for r in storable
    ]
    kept_paths = [r.file_path for r in storable]

    with conn.cursor() as cur:
        if rows:
            psycopg2.extras.execute_values(
                cur,
                """
                INSERT INTO recordings
                    (dataset_version_id, subject_label, session_label, file_path)
                VALUES %s
                ON CONFLICT (dataset_version_id, file_path)
                DO UPDATE SET
                    subject_label = EXCLUDED.subject_label,
                    session_label = EXCLUDED.session_label;
                """,
                rows,
            )
        cur.execute(
            """
            DELETE FROM recordings
            WHERE dataset_version_id = %s AND file_path <> ALL(%s::text[]);
            """,
            (dataset_version_id, kept_paths),
        )
    conn.commit()
    return len(storable), skipped



def get_file_listing(conn, dataset_version_id: int) -> list[dict] | None:
    """The stored listing for one version, or None if it was never fetched."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT listing FROM dataset_file_listings WHERE dataset_version_id = %s;",
            (dataset_version_id,),
        )
        row = cur.fetchone()
    return row[0] if row else None


def get_recordings_without_header(conn, dataset_version_id: int) -> list[dict]:
    """
    The .edf and .bdf recordings of one version whose header is not stored yet, or was
    stored before the signal details were kept.
    """
    with conn.cursor() as cur:
        cur.execute(
            r"""
            SELECT r.id, r.file_path
            FROM recordings r
            LEFT JOIN recording_headers h ON h.recording_id = r.id
            WHERE r.dataset_version_id = %s
              AND r.file_path ~ '\.(edf|bdf)$'
              AND (h.recording_id IS NULL
                   OR (h.signal_samples IS NULL AND h.format_error IS NULL))
            ORDER BY r.file_path;
            """,
            (dataset_version_id,),
        )
        return [{"id": row[0], "file_path": row[1]} for row in cur.fetchall()]


def insert_recording_headers(conn, rows: list[dict]) -> None:
    """Each row has recording_id, file_size and either a `header` or a `format_error`."""
    if not rows:
        return
    values = []
    for row in rows:
        header: EdfHeader | None = row.get("header")
        fields = (
            (header.signals, header.records, header.record_bytes, header.header_bytes,
             header.record_seconds, header.signal_labels, header.signal_samples)
            if header else (None,) * 7
        )
        values.append((row["recording_id"], row["file_size"], *fields, row.get("format_error")))
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO recording_headers
                (recording_id, file_size, signals, records, record_bytes, header_bytes,
                 record_seconds, signal_labels, signal_samples, format_error)
            VALUES %s
            ON CONFLICT (recording_id) DO UPDATE SET
                fetched_at = now(),
                file_size = EXCLUDED.file_size,
                signals = EXCLUDED.signals,
                records = EXCLUDED.records,
                record_bytes = EXCLUDED.record_bytes,
                header_bytes = EXCLUDED.header_bytes,
                record_seconds = EXCLUDED.record_seconds,
                signal_labels = EXCLUDED.signal_labels,
                signal_samples = EXCLUDED.signal_samples,
                format_error = EXCLUDED.format_error;
            """,
            values,
        )
    conn.commit()


def get_recording_headers(conn, dataset_version_id: int) -> list[dict]:
    """
    Every .edf and .bdf recording of one version with its stored header.
    file_size is None for a recording whose header was never fetched.
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            r"""
            SELECT r.file_path, h.file_size, h.signals, h.records, h.record_bytes,
                   h.header_bytes, h.record_seconds, h.signal_labels, h.signal_samples,
                   h.format_error
            FROM recordings r
            LEFT JOIN recording_headers h ON h.recording_id = r.id
            WHERE r.dataset_version_id = %s AND r.file_path ~ '\.(edf|bdf)$'
            ORDER BY r.file_path;
            """,
            (dataset_version_id,),
        )
        return [dict(row) for row in cur.fetchall()]


def get_eeg_sidecars(conn, dataset_version_id: int) -> dict[str, dict | None]:
    """path -> content of the stored _eeg.json files of one version."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT file_path, content FROM eeg_sidecars WHERE dataset_version_id = %s;",
            (dataset_version_id,),
        )
        return dict(cur.fetchall())


def insert_eeg_sidecars(
    conn, dataset_version_id: int, rows: list[tuple[str, dict | None]]
) -> None:
    """Each row is (path, content), with None for a file that holds no JSON object."""
    if not rows:
        return
    with conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """
            INSERT INTO eeg_sidecars (dataset_version_id, file_path, content)
            VALUES %s
            ON CONFLICT (dataset_version_id, file_path) DO NOTHING;
            """,
            [
                (dataset_version_id, path,
                 None if content is None else psycopg2.extras.Json(content))
                for path, content in rows
            ],
        )
    conn.commit()
