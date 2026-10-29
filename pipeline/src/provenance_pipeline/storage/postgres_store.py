import psycopg2
import psycopg2.extras
from src.provenance_pipeline.config import DATABASE_URL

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